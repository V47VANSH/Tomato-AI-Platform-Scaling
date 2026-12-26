package pipeline

import (
	"encoding/json/v2"
	"reflect"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

func TestTheTraceOfAFallback(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.expensive()
		key := &world.document.Keys[0]
		key.OwnerKind, key.ActorID, key.Application, key.Environment = "person", "asha", "support-chat", "production"
		world.says("a", behaviour{fails: providers.TooSlow, firstWord: 2 * time.Second})
		question := world.question("team", "auto")
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		answer.Finish(t.Context())

		trace, ok, session, keyID := answer.Trace(), 200, "conversation", "key of team"
		if question, response := string(trace.Request), string(trace.Response); question != `{"messages":[{"role":"user","content":"Where is my order?"}]}` || response != `{"content":"It is on its way."}` {
			t.Errorf("the texts are %s and %s", question, response)
		}
		trace.Request, trace.Response = nil, nil
		provider, model := "p-b", "b"
		expected := records.Trace{
			Format: 1, RequestID: "request", SessionID: &session, TeamID: "team", KeyID: &keyID, ActorKind: "person", ActorID: "asha",
			Application: "support-chat", Environment: "production", Kind: "live", Route: "default", Strategy: "cheapest", RequestedModel: "auto",
			ServedProvider: &provider, ServedModel: &model, CacheResult: "bypass", FallbackCount: 1,
			Attempts: []records.Attempt{
				{Number: 1, Provider: "p-a", Model: "a", Outcome: "timeout", Breaker: "closed", LatencyMs: 2000},
				{Number: 2, Provider: "p-b", Model: "b", Outcome: "success", StatusCode: &ok, Breaker: "closed", LatencyMs: 1000},
			},
			Guardrails: []records.Finding{}, InputTokens: 5, OutputTokens: 2, Cost: 50, StartedAt: question.ArrivedAt.UTC(),
			DataLevel: "internal", Labels: map[string]string{},
		}
		if !reflect.DeepEqual(trace, expected) {
			t.Errorf("got\n%+v, expected\n%+v", trace, expected)
		}
	})
}

// Somebody asks from the console, with a pass and without a key.
func TestTheTraceAndTheBillOfAPerson(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.expensive()
		world.document.Members = []config.MemberDocument{{TeamID: "team", PersonID: "asha", RoleID: world.document.Roles[0].ID, Access: 1}}
		question := world.question("team", "auto")
		question.Caller.Key = question.Caller.Settings.FindMember("team", "asha")
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		answer.Finish(t.Context())
		if trace := answer.Trace(); trace.KeyID != nil || trace.ActorKind != "person" || trace.ActorID != "asha" || trace.Application != "playground" {
			t.Errorf("the trace says %+v", trace)
		}
		if record := world.onlyRecord(); record.KeyID != nil || record.TeamID != "team" || record.Cost == 0 {
			t.Errorf("the bill says %+v", record)
		}
	})
}

func TestByWhichRouteItWent(t *testing.T) {
	for name, expected := range map[string]string{"auto": "default cheapest", "backwards": "backwards weighted", "b": "default direct"} {
		synctest.Test(t, func(t *testing.T) {
			answer, _ := newWorld(t).ask(newWorld(t).question("team", name))
			if trace := answer.Trace(); trace.Route+" "+trace.Strategy != expected {
				t.Errorf("%s: got %s %s", name, trace.Route, trace.Strategy)
			}
		})
	}
}

// The end of a stream decides how its last attempt is judged.
func TestTheTraceOfAStream(t *testing.T) {
	for _, testCase := range []struct {
		behaviour behaviour
		pieces    int // that the caller reads before they leave. 0: all
		outcome   string
		said      string
		took      int64 // a second for the first word, if it answers slowly, and one for each time the caller asks
	}{
		{answers, 0, "success", "It is on its way.", 8000}, // five words, the usage, the end
		{behaviour{breaksOff: true}, 0, "stream_broken", "It is ", 3000},
		{answers, 2, "caller_left", "It is ", 3000},
	} {
		synctest.Test(t, func(t *testing.T) {
			world := newWorld(t)
			world.says("a", testCase.behaviour)
			question := world.question("team", "auto")
			question.Request.Stream = true
			answer, problem := world.ask(question)
			if problem != nil {
				t.Fatal(problem)
			}
			for number := 1; ; number++ {
				time.Sleep(time.Second)
				if _, err := answer.Stream.Next(); err != nil || number == testCase.pieces {
					break
				}
			}
			answer.Stream.Close()
			trace := answer.Trace()
			if len(trace.Attempts) != 1 || trace.Attempts[0].Outcome != testCase.outcome || !trace.IsStream {
				t.Errorf("got %+v", trace.Attempts)
			}
			if trace.Attempts[0].LatencyMs != testCase.took {
				t.Errorf("it took %d ms", trace.Attempts[0].LatencyMs)
			}
			if !strings.Contains(string(trace.Response), `"`+testCase.said+`"`) {
				t.Errorf("the answer is %s", trace.Response)
			}
			if answer.Attempts[0].Result != Answered {
				t.Error("describing it has changed it")
			}
		})
	}
}

func TestHowEachResultIsNamed(t *testing.T) {
	names := map[providers.FailureKind]string{
		providers.Unreachable: "connection_error", providers.TooSlow: "timeout", providers.TimedOut: "timeout", providers.ServerError: "http_error",
		providers.RateLimited: "rate_limited", providers.OurMistake: "http_error", providers.CallersMistake: "http_error",
		providers.BrokenAnswer: "stream_broken", providers.CallerLeft: "caller_left", providers.Chaos: "http_error", Skipped: "skipped_open_breaker",
	}
	for kind, expected := range names {
		answer := Answer{Attempts: []Attempt{{Result: string(kind), Status: 429, Breaker: "open"}, {Result: Answered}}}
		got := answer.describeAttempts()
		if got[0].Outcome != expected || got[0].IsChaos != (kind == providers.Chaos) || *got[0].StatusCode != 429 || got[0].Breaker != "open" {
			t.Errorf("%s: got %+v", kind, got[0])
		}
		if got[1].Number != 2 || got[1].StatusCode != nil {
			t.Errorf("the second one is %+v", got[1])
		}
	}
}

// Nothing may bring personal data into a trace: not the question, the name of a session or model, what a model makes up,
// or a request that was refused.
func TestNoTraceHasPersonalData(t *testing.T) {
	const phone = "98765 43210"
	cases := []struct {
		name     string
		change   func(*world, *Question)
		problem  string
		expected []records.Finding
	}{
		{"an answer", func(world *world, question *Question) {
			world.says("a", behaviour{says: "[PHONE_1] or our own number 91234 56789"})
		}, "", []records.Finding{{Kind: "phone", Count: 1}}},
		{"a tool call", func(world *world, question *Question) {
			world.says("a", behaviour{calls: `{"to": "[PHONE_1]", "copy": "91234 56789"}`})
		}, "", []records.Finding{{Kind: "phone", Count: 1}}},
		{"a strict team", func(world *world, question *Question) {
			question.Caller.Key.Team.PersonalData = "block"
		}, chat.CodeInvalidRequest, []records.Finding{{Kind: "phone", Count: 1}}},
		{"a blocked topic", func(world *world, question *Question) {
			question.Caller.Key.Team.BlockedTopics = []string{"number"}
		}, chat.CodeBlockedTopic, []records.Finding{{Kind: "phone", Count: 1}, {Kind: "blocked_topic", Count: 1}}},
		{"no money", func(world *world, question *Question) {
			world.limiter.refusal = &limits.Refusal{Reason: limits.NoMoneyLeft, IsShared: true}
		}, chat.CodeBudgetExceeded, []records.Finding{{Kind: "phone", Count: 1}}},
		{"nobody answers", func(world *world, question *Question) {
			for _, name := range []string{"a", "b", "c"} {
				world.says(name, behaviour{fails: providers.ServerError, explains: phone})
			}
		}, chat.CodeAllProvidersFailed, []records.Finding{{Kind: "phone", Count: 1}}},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				world := newWorld(t)
				question := world.question("team", "auto").says("My number is " + phone)
				question.Session, question.Request.Model = "call "+phone, "for "+phone
				testCase.change(world, &question)
				answer, problem := world.ask(question)
				if problem != nil && problem.Code != testCase.problem || problem == nil && testCase.problem != "" {
					t.Fatalf("got %v", problem)
				}
				trace := answer.Trace()
				text, err := json.Marshal(trace)
				if err != nil {
					t.Fatal(err)
				}
				if strings.Contains(string(text), "43210") || strings.Contains(string(text), "56789") {
					t.Errorf("the trace says %s", text)
				}
				if !strings.Contains(string(trace.Request), "My number is [PHONE_1]") || *trace.SessionID != "call [PHONE_1]" || trace.RequestedModel != "for [PHONE_1]" {
					t.Errorf("the trace says %s", text)
				}
				if !reflect.DeepEqual(trace.Guardrails, testCase.expected) {
					t.Errorf("found %+v", trace.Guardrails)
				}
				if (testCase.problem == "") != (trace.ServedModel != nil) || (testCase.problem == "") != (trace.Response != nil) {
					t.Errorf("who answered? %s", text)
				}
			})
		})
	}
}

func TestTheTraceOfARepair(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.expensive()
		world.document.Teams[0].SchemaRepair = true
		world.says("a", behaviour{says: "no JSON"}, behaviour{says: `{"a":1}`})
		answer, problem := world.ask(world.question("team", "auto").demands(t, `{"type":"json_object"}`))
		if problem != nil {
			t.Fatal(problem)
		}
		trace := answer.Trace()
		if len(trace.Attempts) != 2 || trace.InputTokens != 10 || trace.OutputTokens != 4 || trace.Cost != 50 ||
			!reflect.DeepEqual(trace.Guardrails, []records.Finding{{Kind: "schema_repair", Count: 1}}) {
			t.Errorf("got %+v", trace)
		}
		if !strings.Contains(string(trace.Response), `{\"a\":1}`) || !strings.Contains(string(trace.Request), `"response_format":"json_object"`) {
			t.Errorf("got %s and %s", trace.Request, trace.Response)
		}
	})
}

func TestARequestThatNobodyCouldReadHasATraceToo(t *testing.T) {
	answer, problem := newWorld(t).ask(newWorld(t).question("team", "auto").content("{"))
	if problem == nil {
		t.Fatal("it was read")
	}
	if trace := answer.Trace(); string(trace.Request) != `{"messages":[]}` || trace.RequestedModel != "" || trace.Route != "default" {
		t.Errorf("got %+v", trace)
	}
}

// content sets the raw JSON of the only message.
func (question Question) content(text string) Question {
	question.Request.Messages = []chat.Message{{Role: "user", Content: []byte(text)}}
	return question
}

func describeTexts(contents ...string) string {
	request := chat.Request{}
	for _, content := range contents {
		request.Messages = append(request.Messages, say("user", content))
	}
	return string(describeQuestion(request))
}

func TestALongQuestionIsCut(t *testing.T) {
	if text := describeTexts("first", "second"); text != `{"messages":[{"role":"user","content":"first"},{"role":"user","content":"second"}]}` {
		t.Errorf("a short one: %s", text)
	}
	long := strings.Repeat("ü", longestText)
	if text := describeTexts(long, "the end"); !strings.Contains(text, `üü"},{"role":"user","content":"the end"}],"is_cut":true`) || strings.Contains(text, "\ufffd") || len(text) > longestText+200 {
		t.Errorf("a long one before a short one: %d bytes, …%s", len(text), text[len(text)-90:])
	}
	if text := describeTexts("first", long, "the end"); strings.Contains(text, "first") {
		t.Error("something after a gap")
	}

	// Exactly as much as there is room for, and one byte more.
	exact := strings.Repeat("x", longestText-32-len("user")-2) // 2 quotes
	if text := describeTexts("first", exact); strings.Contains(text, "first") || !strings.Contains(text, exact) || !strings.Contains(text, "is_cut") {
		t.Error("the last message had room")
	}
	if text := describeTexts(exact); strings.Contains(text, "is_cut") {
		t.Error("it was cut although there was room")
	}
	if text := describeTexts(exact + "x"); !strings.Contains(text, "is_cut") {
		t.Error("it was not cut although there was no room")
	}
	if left := strings.Count(describeTexts(strings.Repeat("x", 2*longestText)), "x"); left != longestText-32-1 { // 1 quote
		t.Errorf("%d letters are left of it", left)
	}
	// If there is only room for the name of a speaker, nothing is shown of them.
	if text := describeTexts("first", exact[32:]); strings.Count(text, "role") != 1 || !strings.Contains(text, "is_cut") {
		t.Errorf("no room for a word: %d messages", strings.Count(text, "role"))
	}
	if text := describeTexts("first", exact[33:]); strings.Count(text, "role") != 2 {
		t.Errorf("room for one letter: %d messages", strings.Count(text, "role"))
	}
	// Fields that we do not know need room as well.
	unknown := chat.Message{Role: "user", Content: []byte(`"x"`), Unknown: []byte(`{"name":"` + strings.Repeat("y", longestText) + `"}`)}
	if text := string(describeQuestion(chat.Request{Messages: []chat.Message{unknown}})); !strings.Contains(text, "is_cut") || strings.Contains(text, "yy") {
		t.Error("an unknown field had no limit")
	}
}

func TestWhatElseATraceSaysAboutAQuestion(t *testing.T) {
	half, seven, eight := 0.5, 7, 8
	request := chat.Request{Temperature: &half, MaxTokens: &seven}
	if text := string(describeQuestion(request)); text != `{"messages":[],"temperature":0.5,"max_tokens":7}` {
		t.Errorf("got %s", text)
	}
	request.MaxCompletionTokens, request.Tools = &eight, append(request.Tools, []byte("{}"), []byte("{}"))
	if text := string(describeQuestion(request)); text != `{"messages":[],"tools":2,"temperature":0.5,"max_tokens":8}` {
		t.Errorf("got %s", text)
	}
	request = chat.Request{Messages: []chat.Message{{Role: "user", Content: []byte("\"\xff\"")}}}
	if text := string(describeQuestion(request)); !strings.Contains(text, "user") {
		t.Errorf("letters that are not UTF-8: %s", text)
	}
}

func TestALongAnswerIsCut(t *testing.T) {
	keep := func(text string) string { return text }
	word := func(text string) chat.Delta { return chat.Delta{Content: &text} }
	call := func(name, arguments string) chat.Delta {
		return chat.Delta{ToolCalls: []chat.ToolCall{{Function: chat.CalledFunction{Name: name, Arguments: arguments}}}}
	}

	var two said
	for _, delta := range []chat.Delta{word("I look. "), call("find", `{"id":`), call("", ` 5}`), call("pay", `{}`)} {
		two.add(delta)
	}
	if text := string(two.describe(keep)); text != `{"content":"I look. ","tool_calls":"find {\"id\": 5}\npay {}"}` {
		t.Errorf("two calls: %s", text)
	}

	var exact said
	exact.add(word(strings.Repeat("x", longestText)))
	if exact.isCut {
		t.Error("it was cut although there was room")
	}
	exact.add(word("y"))
	if !exact.isCut || exact.text.Len() != longestText {
		t.Error("it was not cut although there was no room")
	}

	var both said
	both.add(call("find", strings.Repeat("y", 1000)))
	both.add(word(strings.Repeat("x", longestText)))
	if both.text.Len()+both.calls.Len() != longestText || !both.isCut {
		t.Errorf("%d bytes are left of a call and a long text", both.text.Len()+both.calls.Len())
	}

	// The cut is in the middle of a phone number. Half a number would not be recognised as one.
	var number said
	number.add(word(strings.Repeat("x", longestText-15) + " call 98765 43210"))
	number.add(word("nothing after the gap"))
	if text := string(number.describe(keep)); !strings.HasSuffix(text, `xx call","is_cut":true}`) {
		t.Errorf("…%s", text[len(text)-60:])
	}
}

func TestWithoutLastNumber(t *testing.T) {
	for text, expected := range map[string]string{
		"call 98765 43": "call", "call +91-98": "call", "mail asha@exam": "mail", "987": "", "": "", "word": "word", "two words": "two",
		`{"to": "98765`: `{"to":`, "(022) 12": "",
	} {
		if got := withoutLastNumber(text); got != expected {
			t.Errorf("%q: got %q, expected %q", text, got, expected)
		}
	}
}

func TestForWhomAnAgentWorks(t *testing.T) {
	for _, person := range []string{"", "person-7"} {
		world := newWorld(t)
		question := world.question("team", "a")
		key := *question.Caller.Key
		key.OwnerKind, key.ActorID = config.OwnedByAgent, "agent-1"
		if person != "" {
			key.OnBehalfOf = &config.Key{OwnerKind: config.OwnedByPerson, ActorID: person}
		}
		question.Caller.Key = &key
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		trace := answer.Trace()
		if trace.AgentID == nil || *trace.AgentID != "agent-1" || (trace.OnBehalfOf != nil) != (person != "") {
			t.Errorf("person %q: got %v and %v", person, trace.AgentID, trace.OnBehalfOf)
		}
	}
}

func TestARefusedQuestionCostsNothing(t *testing.T) {
	world := newWorld(t)
	answer, problem := world.ask(world.question("team", "empty"))
	if problem == nil || answer.Cost() != 0 {
		t.Errorf("got %v, for %d", problem, answer.Cost())
	}
}
