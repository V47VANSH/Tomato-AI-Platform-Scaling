package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"errors"
	"net/http"
	"slices"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/records"
)

// onePerson is asked about calls, and remembers them. Every fingerprint is the text itself.
type onePerson struct {
	asked  []config.WaitingCall
	answer config.Decision
	isAway bool
}

func (*onePerson) Fingerprint(text string) string { return text }

func (person *onePerson) AskAboutCall(ctx context.Context, call config.WaitingCall) (config.Decision, error) {
	person.asked = append(person.asked, call)
	if deadline, isSet := ctx.Deadline(); !isSet || time.Until(deadline) > 5*time.Second || time.Until(deadline) < 4*time.Second {
		return config.Decision{}, errors.New("a call must wait for some seconds, and not for ever")
	}
	if person.isAway {
		return config.Decision{}, errAway
	}
	return person.answer, nil
}

// toolbox is a tool that cancels orders, and somebody who wants to use it.
type toolbox struct {
	*world
	person   *onePerson
	question ToolQuestion
	says     func(context.Context) (ToolResult, error)
	got      []string // what may be kept of each call that reached the tool
}

func newToolbox(world *world) *toolbox {
	world.t.Helper()
	box := &toolbox{world: world, person: &onePerson{}}
	world.pipeline = New(Parts{PlacesPerModel: 100, Limiter: world.limiter, Book: world.book, Approvals: box.person})
	server := &config.ToolServer{Name: "orders", DataLevel: config.Internal, ResultLevel: config.Internal}
	box.question = ToolQuestion{
		ID: "call", Caller: world.question("team", "auto").Caller, Door: "orders", ArrivedAt: time.Now(), DataLevel: config.Internal,
		Tool:      config.OfferedTool{Name: "cancel", Tool: &config.Tool{ID: "tool-1", Name: "cancel", Server: server, Effect: config.Reads}},
		Arguments: jsontext.Value(`{"order": 7}`),
	}
	box.says = func(context.Context) (ToolResult, error) { return ToolResult{Texts: []string{"Done"}}, nil }
	return box
}

func (box *toolbox) use(arguments string) (ToolResult, records.Trace, *chat.Error) {
	box.t.Helper()
	if arguments != "" {
		box.question.Arguments = jsontext.Value(arguments)
	}
	return box.pipeline.UseTool(box.t.Context(), box.question, func(ctx context.Context, clean jsontext.Value) (ToolResult, error) {
		box.got = append(box.got, string(clean))
		return box.says(ctx)
	})
}

// change gives the caller another key, and leaves the key of everybody else as it is.
func (box *toolbox) change(how func(*config.Key)) {
	key := *box.question.Caller.Key
	how(&key)
	box.question.Caller.Key = &key
}

// An approval is for one caller, one tool and the same values. Nobody else can use it.
func TestAnApprovalIsForOneCaller(t *testing.T) {
	asha, ravi := &config.Key{OwnerKind: config.OwnedByPerson, ActorID: "asha"}, &config.Key{OwnerKind: config.OwnedByPerson, ActorID: "ravi"}
	seen := map[string]string{}
	for name, test := range map[string]struct {
		change func(*config.Key)
		person string // who may not approve it themselves
	}{
		"a program":                   {func(key *config.Key) { key.Application, key.Environment = "shop", "production" }, ""},
		"the same while it is tested": {func(key *config.Key) { key.Application, key.Environment = "shop", "staging" }, ""},
		"another program":             {func(key *config.Key) { key.Application, key.Environment = "chat", "production" }, ""},
		"a person":                    {func(key *config.Key) { key.OwnerKind, key.ActorID = config.OwnedByPerson, "asha" }, "asha"},
		"another person":              {func(key *config.Key) { key.OwnerKind, key.ActorID = config.OwnedByPerson, "ravi" }, "ravi"},
		"an agent for a person": {func(key *config.Key) {
			key.OwnerKind, key.ActorID, key.OnBehalfOf = config.OwnedByAgent, "agent-1", asha
		}, "asha"},
		"the same for another person": {func(key *config.Key) {
			key.OwnerKind, key.ActorID, key.OnBehalfOf = config.OwnedByAgent, "agent-1", ravi
		}, "ravi"},
		"another agent for this person": {func(key *config.Key) {
			key.OwnerKind, key.ActorID, key.OnBehalfOf = config.OwnedByAgent, "agent-2", asha
		}, "asha"},
		"an agent on its own": {func(key *config.Key) { key.OwnerKind, key.ActorID = config.OwnedByAgent, "agent-1" }, ""},
	} {
		box := newToolbox(newWorld(t))
		box.question.Tool.NeedsApproval = true
		box.change(test.change)
		_, trace, problem := box.use("")
		if problem == nil || problem.Code != approvalNeeded || problem.Status != http.StatusForbidden || len(box.got) != 0 || len(box.person.asked) != 1 {
			t.Fatalf("%s: got %v, and the tool got %q", name, problem, box.got)
		}
		if trace.ErrorCode == nil || *trace.ErrorCode != approvalNeeded {
			t.Errorf("%s: the trace says %v", name, trace.ErrorCode)
		}
		call := box.person.asked[0]
		if other, isThere := seen[call.Fingerprint]; isThere {
			t.Errorf("an approval for %q also works for %q", name, other)
		}
		seen[call.Fingerprint] = name
		if (call.PersonID == nil) != (test.person == "") || call.PersonID != nil && *call.PersonID != test.person {
			t.Errorf("%s: %v has asked", name, call.PersonID)
		}
	}
}

func TestAnApprovalIsForTheSameValues(t *testing.T) {
	box := newToolbox(newWorld(t))
	box.question.Tool.NeedsApproval, box.person.answer = true, config.Decision{Status: "approved"}
	for _, arguments := range []string{`{"order": 7, "why": "late"}`, `{ "why":"late","order":7.0}`, `{"order": 8, "why": "late"}`} {
		if _, _, problem := box.use(arguments); problem != nil {
			t.Fatal(problem)
		}
	}
	asked := box.person.asked
	if asked[0].Fingerprint != asked[1].Fingerprint || asked[0].Fingerprint == asked[2].Fingerprint {
		t.Errorf("got %+v", asked)
	}
	if len(box.got) != 3 {
		t.Errorf("the tool got %q", box.got)
	}

	box.person.answer = config.Decision{Status: "refused", Reason: "It is on its way."}
	if _, _, problem := box.use(""); problem == nil || problem.Code != approvalRefused || !strings.Contains(problem.Message, "It is on its way.") {
		t.Errorf("got %v", problem)
	}
	box.person.isAway = true
	if _, _, problem := box.use(""); problem == nil || problem.Status != http.StatusServiceUnavailable {
		t.Errorf("got %v", problem)
	}
	box.pipeline.approvals = nil
	if _, _, problem := box.use(""); problem == nil || problem.Status != http.StatusServiceUnavailable {
		t.Errorf("got %v", problem)
	}
	if len(box.got) != 3 {
		t.Errorf("a call without approval reached the tool: %q", box.got)
	}
}

func TestPersonalDataAndTools(t *testing.T) {
	const withData, without = `{"mail": "asha@example.com"}`, `{"order": 7}`
	for name, test := range map[string]struct {
		mode, arguments string
		mayGet          config.DataLevel
		problem         string // a part of what the caller reads. Empty: it works
	}{
		"nothing personal":                   {"block", without, config.Internal, ""},
		"the team refuses such data":         {"block", withData, config.Confidential, "personal data"},
		"the server may not get it":          {"redact", withData, config.Internal, `has said in this conversation. Personal data makes a call confidential.`},
		"the server may get it":              {"redact", withData, config.Confidential, ""},
		"nothing personal for such a server": {"redact", without, config.Confidential, ""},
	} {
		world := newWorld(t)
		world.document.Teams[0].PIIMode = test.mode
		box := newToolbox(world)
		box.question.Tool.Server.DataLevel = test.mayGet
		_, trace, problem := box.use(test.arguments)
		if test.problem == "" {
			if problem != nil || len(box.got) != 1 || strings.Contains(box.got[0], "asha") {
				t.Errorf("%s: got %v, and %q may be kept", name, problem, box.got)
			}
			continue
		}
		if problem == nil || !strings.Contains(strings.ToLower(problem.Message), strings.ToLower(test.problem)) || len(box.got) != 0 {
			t.Errorf("%s: got %v, and the tool got %q", name, problem, box.got)
		}
		if trace.OverheadMs != trace.TotalMs || len(trace.Attempts) != 0 {
			t.Errorf("%s: the trace is about a call that never happened: %+v", name, trace)
		}
	}
}

// Calls of tools have requests per minute of their own, and cost nothing here.
func TestCallsOfToolsAreCounted(t *testing.T) {
	box := newToolbox(newWorld(t))
	if _, _, problem := box.use(""); problem != nil || len(box.limiter.asked) != 0 {
		t.Errorf("without a limit nobody has to be asked: %v, %+v", problem, box.limiter.asked)
	}

	box.change(func(key *config.Key) { key.PerMinute, key.CountsAs = new(5), "key-1" })
	if _, _, problem := box.use(""); problem != nil {
		t.Fatal(problem)
	}
	if asked := box.limiter.asked; len(asked) != 1 || asked[0].Key.CountsAs != "key-1/tools" || !asked[0].IsTool {
		t.Errorf("the limiter was asked %+v", asked)
	}
	if settled := box.limiter.settled; len(settled) != 1 || settled[0] != (limits.Amount{}) {
		t.Errorf("they pay %+v", settled)
	}
	if box.question.Caller.Key.CountsAs != "key-1" {
		t.Error("the key itself has changed, so its questions to models are counted as tools")
	}

	box.limiter.refusal = &limits.Refusal{Reason: limits.TooManyRequests, RetryAfter: time.Second}
	if _, _, problem := box.use(""); problem == nil || problem.Status != http.StatusTooManyRequests {
		t.Errorf("got %v", problem)
	}
	box.limiter.refusal, box.limiter.isDown = nil, true
	if _, _, problem := box.use(""); problem == nil || problem.Status != http.StatusServiceUnavailable {
		t.Errorf("got %v", problem)
	}
	if len(box.got) != 2 {
		t.Errorf("a call that was not admitted reached the tool: %q", box.got)
	}
}

func TestPoliciesReadWhatGoesToAToolAndComesBack(t *testing.T) {
	for name, test := range map[string]struct {
		place, action, arguments, says string
		expected                       string // what the caller reads. Empty: it is refused
		isCalled                       bool
	}{
		"nothing bad":                 {"before_tool", "refuse", `{"note": "mint"}`, "basil", "basil", true},
		"bad values":                  {"before_tool", "refuse", `{"note": "basil"}`, "mint", "", false},
		"values are never hidden":     {"before_tool", "hide", `{"note": "basil"}`, "mint", "", false},
		"a bad result":                {"after_tool", "refuse", `{"note": "mint"}`, "with basil", "", true},
		"a result without the word":   {"after_tool", "hide", `{"note": "basil"}`, "with basil", "with [REMOVED]", true},
		"a policy for something else": {"question", "refuse", `{"note": "basil"}`, "with basil", "with basil", true},
	} {
		world := newWorld(t)
		world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}, WhenFound: test.action}, config.PolicyDocument{Places: []string{test.place}})
		box := newToolbox(world)
		box.says = func(context.Context) (ToolResult, error) { return ToolResult{Texts: []string{test.says}}, nil }
		result, _, problem := box.use(test.arguments)
		if (problem == nil) != (test.expected != "") || (len(box.got) == 1) != test.isCalled {
			t.Errorf("%s: got %v, and the tool got %q", name, problem, box.got)
			continue
		}
		if problem == nil && !slices.Equal(result.Texts, []string{test.expected}) {
			t.Errorf("%s: the caller reads %q", name, result.Texts)
		}
	}
}

func TestWhatATraceSaysAboutATool(t *testing.T) {
	left := func(ctx context.Context) (ToolResult, error) { return ToolResult{}, context.Canceled }
	for name, test := range map[string]struct {
		says          func(context.Context) (ToolResult, error)
		status        int
		code, outcome string
	}{
		"it worked":             {func(context.Context) (ToolResult, error) { return ToolResult{Texts: []string{"Done"}}, nil }, 200, "", "success"},
		"it has nothing to say": {func(context.Context) (ToolResult, error) { return ToolResult{}, nil }, 200, "", "success"},
		"it says it did not":    {func(context.Context) (ToolResult, error) { return ToolResult{HasError: true}, nil }, 200, toolSaysError, "success"},
		"nobody is there":       {func(context.Context) (ToolResult, error) { return ToolResult{}, errAway }, 502, toolFailed, "connection_error"},
		"it takes too long":     {func(context.Context) (ToolResult, error) { return ToolResult{}, context.DeadlineExceeded }, 502, toolFailed, "timeout"},
		"we did not even ask it": {func(context.Context) (ToolResult, error) {
			return ToolResult{}, chat.PermissionDenied("Sign in first.")
		}, 403, "permission_denied", ""},
	} {
		t.Run(name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				box := newToolbox(newWorld(t))
				time.Sleep(time.Second)
				box.says = func(ctx context.Context) (ToolResult, error) {
					time.Sleep(2 * time.Second)
					return test.says(ctx)
				}
				result, trace, _ := box.use("")
				code := ""
				if trace.ErrorCode != nil {
					code = *trace.ErrorCode
				}
				if trace.StatusCode != test.status || code != test.code || trace.TotalMs != 3000 || trace.OverheadMs != 1000 {
					t.Errorf("got %d %q after %v ms, of which %v were ours", trace.StatusCode, code, trace.TotalMs, trace.OverheadMs)
				}
				if (trace.Response != nil) != (len(result.Texts) > 0) {
					t.Errorf("the trace keeps %v", trace.Response)
				}
				if test.outcome == "" {
					if len(trace.Attempts) != 0 || trace.ServedProvider != nil {
						t.Errorf("got %+v", trace.Attempts)
					}
					return
				}
				if len(trace.Attempts) != 1 || trace.Attempts[0].Outcome != test.outcome || trace.Attempts[0].LatencyMs != 2000 || *trace.ServedProvider != "orders" {
					t.Errorf("got %+v", trace.Attempts)
				}
			})
		})
	}

	box := newToolbox(newWorld(t))
	box.says = left
	ctx, leave := context.WithCancel(t.Context())
	leave()
	_, trace, problem := box.pipeline.UseTool(ctx, box.question, func(ctx context.Context, _ jsontext.Value) (ToolResult, error) { return left(ctx) })
	if problem != callerLeft || trace.Attempts[0].Outcome != outcomes["caller_left"] {
		t.Errorf("got %v and %+v", problem, trace.Attempts)
	}
}

// The time that somebody else needs to check a call is not our own.
func TestAToolWaitsForSomebodyElsesCheck(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world, outsider := newWorld(t), service()
		check := world.addOutsider("web", outsider, config.PolicyDocument{Places: []string{"before_tool"}})
		check.IfItFails, outsider.isSlow = "pass", true
		box := newToolbox(world)
		box.says = func(context.Context) (ToolResult, error) {
			time.Sleep(2 * time.Second)
			return ToolResult{}, nil
		}
		if _, trace, problem := box.use(""); problem != nil || trace.TotalMs != 7000 || trace.OverheadMs != 0 {
			t.Errorf("got %v after %v ms, of which %v were ours", problem, trace.TotalMs, trace.OverheadMs)
		}
	})
}
