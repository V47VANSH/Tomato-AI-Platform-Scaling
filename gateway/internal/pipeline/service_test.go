package pipeline

import (
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// addWorker adds a model or web service that does something else than chats. says is its answer.
func (world *world) addWorker(kind, does string, says *outsider) {
	world.providers.outsider = says
	world.document.Providers = append(world.document.Providers, config.ProviderDocument{Name: "outside", DataLevel: "internal"})
	world.document.Models = append(world.document.Models, config.ModelDocument{ID: "model desk", Name: "desk", Kind: kind, Provider: "outside", UpstreamName: does, CallPrice: 7})
	world.give("team", "a desk", "default")
}

// calling is a call of the web service "desk".
func (world *world) calling(body string) Question {
	question := world.question("team", "desk")
	question.Request = chat.Request{Task: chat.Service, Model: "desk", Call: &chat.Call{Method: http.MethodPost, ContentType: "application/json", Body: []byte(body)}}
	return question
}

// What a value would be replaced with means nothing to a service. So a call with it does not happen.
func TestInACallNothingIsHidden(t *testing.T) {
	world := newWorld(t)
	world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}, WhenFound: "hide"}, config.PolicyDocument{Places: []string{"question"}})
	world.addWorker("service", "POST /check", service())
	if _, problem := world.ask(world.calling(`{"note": "basil"}`)); problem == nil || problem.Code != chat.CodeGuardrailRefused || len(world.providers.outsider.got) != 0 {
		t.Errorf("got %v, and the service got %q", problem, world.providers.outsider.got)
	}
	if _, problem := world.ask(world.calling(`{"note": "mint"}`)); problem != nil {
		t.Error(problem)
	}
}

func TestPoliciesReadTheAnswerOfAService(t *testing.T) {
	for says, isRefused := range map[string]bool{`{"note": "basil"}`: true, `{"note": "mint"}`: false, "\xff basil": false} { // the last one is no text
		world := newWorld(t)
		world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}}, config.PolicyDocument{Places: []string{"answer"}})
		world.addWorker("service", "POST /check", &outsider{saysFine: says})
		answer, problem := world.ask(world.calling(`{}`))
		if (problem != nil) != isRefused {
			t.Errorf("%q: got %v", says, problem)
		}
		answer.Finish(t.Context())
		if world.limiter.settled[0].MicroRupees != 7 { // the service has worked in any case
			t.Errorf("%q: they pay %+v", says, world.limiter.settled)
		}
	}
}

func TestSensitiveDataStaysAwayFromOtherModelsToo(t *testing.T) {
	for _, testCase := range []struct {
		kind, does string
		task       chat.Task
	}{{"service", "POST /check", chat.Service}, {"embedding", "small", chat.Embedding}} {
		for level, isRefused := range map[config.DataLevel]bool{config.Internal: false, config.Confidential: true} {
			world := newWorld(t)
			world.addWorker(testCase.kind, testCase.does, service())
			question := world.calling(`{}`)
			question.DataLevel = level
			if testCase.task != chat.Service {
				question.Request = chat.Request{Task: testCase.task, Model: "desk", Unknown: []byte(`{"input": "hello"}`)}
			}
			_, problem := world.ask(question)
			if (problem != nil) != isRefused || (len(world.providers.outsider.got) == 0) != isRefused {
				t.Errorf("%s with %s data: got %v", testCase.kind, level, problem)
			}
		}
	}
}

func TestAnotherKindOfModelIsNotAsked(t *testing.T) {
	world := newWorld(t)
	world.addWorker("embedding", "small", service())
	question := world.question("team", "a")
	question.Request.Task, question.Request.Messages = chat.Embedding, nil
	if _, problem := world.ask(question); problem == nil || !strings.Contains(problem.Message, "another kind of request: chat") || world.asked() != "" {
		t.Errorf("got %v", problem)
	}
	if _, problem := world.ask(world.question("team", "desk")); problem == nil {
		t.Error("a model for embeddings was asked for a chat")
	}
}

// Two parts of one stream that say the same are one line, and different things are not.
func TestTheSameFindingIsCounted(t *testing.T) {
	ours, theirs := &config.Policy{Name: "ours"}, &config.Policy{Name: "theirs"}
	guard := &guard{}
	guard.note(ours, "words", "answer", noted, 1)
	guard.note(ours, "words", "answer", noted, 2)
	guard.note(theirs, "words", "answer", noted, 1)
	guard.note(ours, "secrets", "answer", noted, 1)
	guard.note(ours, "words", "question", noted, 1)
	guard.note(ours, "words", "answer", hidden, 1)
	if len(guard.findings) != 5 || guard.findings[0].Count != 3 {
		t.Errorf("got %+v", guard.findings)
	}
}

func TestACallInATrace(t *testing.T) {
	for expected, call := range map[string]chat.Call{
		`"POST desk"`:                       {Method: "POST"},
		`"GET desk/orders/1?full=yes"`:      {Method: "GET", Rest: "/orders/1", Query: "full=yes"},
		`"POST desk/orders\n{\"a\":\"b\"}"`: {Method: "POST", Rest: "orders", Body: []byte(`{"a":"b"}`)},
	} {
		if got := describeCall("desk", call); string(got.Content) != expected || got.Role != "user" {
			t.Errorf("got %s and not %s", got.Content, expected)
		}
	}
}

func TestOnlyACallThatWorkedCosts(t *testing.T) {
	for status, costs := range map[int]bool{200: true, 302: true, 399: true, 400: false, 500: false} {
		meter := &meter{}
		if meter.noteReply(&chat.Reply{Status: status, Body: []byte("ok")}) != costs || meter.told == nil {
			t.Errorf("%d: it should be %t", status, costs)
		}
	}
}

var _ providers.Worker = (*outsider)(nil)
