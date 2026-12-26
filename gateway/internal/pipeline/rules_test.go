package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// rules gives a model of the default route its rules. The models are a, b and c, in this order.
func (world *world) rules(model string, rules config.RulesDocument) {
	targets := world.document.Routes[0].Targets
	for position := range targets {
		if targets[position].Model == model {
			targets[position].Rules = &rules
		}
	}
}

func TestTriesAndErrorsAfterWhichWeGoOn(t *testing.T) {
	for _, testCase := range []struct {
		name     string
		rules    config.RulesDocument
		fails    providers.FailureKind
		expected string
	}{
		{"as usual", config.RulesDocument{}, providers.ServerError, "a a b"},
		{"one try", config.RulesDocument{Tries: 1}, providers.ServerError, "a b"},
		{"three tries", config.RulesDocument{Tries: 3}, providers.ServerError, "a a a b"},
		{"a refusal", config.RulesDocument{}, providers.CallersMistake, "a"},
		{"a refusal that is not final", config.RulesDocument{GoOnAfter: []int{http.StatusBadRequest}}, providers.CallersMistake, "a b"},
	} {
		synctest.Test(t, func(t *testing.T) {
			world := newWorld(t)
			world.says("a", behaviour{fails: testCase.fails, status: http.StatusBadRequest})
			world.rules("a", testCase.rules)
			_, _ = world.ask(world.question("team", "auto"))
			if got := world.asked(); got != testCase.expected {
				t.Errorf("%s: asked %q, expected %q", testCase.name, got, testCase.expected)
			}
		})
	}
}

func TestARequestThatEveryModelRefusesIsTheCallersMistake(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		for _, model := range []string{"a", "b", "c"} {
			world.says(model, behaviour{fails: providers.CallersMistake, status: http.StatusBadRequest, explains: "too hot"})
			world.rules(model, config.RulesDocument{GoOnAfter: []int{http.StatusBadRequest}})
		}
		_, problem := world.ask(world.question("team", "auto"))
		if world.asked() != "a b c" || problem == nil || problem.Status != http.StatusBadRequest || !strings.Contains(problem.Message, "too hot") {
			t.Errorf("got %+v", problem)
		}
	})
}

func TestSettingsAndHeadersOfAModel(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", behaviour{fails: providers.OurMistake})
		cool, short := 0.1, 50
		world.rules("a", config.RulesDocument{
			Headers: map[string]string{"X-Region": "south"}, FirstWordMs: 3000,
			Settings: config.ModelSettings{Temperature: &cool, MaxTokens: &short, Others: map[string]jsontext.Value{"seed": jsontext.Value("7")}},
		})
		question := world.question("team", "auto")
		question.Request.Unknown = jsontext.Value(`{"seed":1,"user":"x"}`)
		if _, problem := world.ask(question); problem != nil {
			t.Fatal(problem)
		}
		first, second := world.providers.got[0], world.providers.got[1]
		if *first.Temperature != cool || *first.MaxTokens != short || string(first.Unknown) != `{"seed":7,"user":"x"}` ||
			first.Headers["X-Region"] != "south" || first.FirstWord != 3*time.Second {
			t.Errorf("the first model got %+v", first)
		}
		if second.Temperature != nil || second.MaxTokens != nil || string(second.Unknown) != `{"seed":1,"user":"x"}` || second.Headers != nil || second.FirstWord != 0 {
			t.Errorf("the second model got settings of the first: %+v", second)
		}
		// Reserved is what the first model may cost: its own limit counts, and not the usual length.
		if estimate := world.limiter.estimates[0]; estimate.Tokens > 100 {
			t.Errorf("reserved %+v", estimate)
		}
	})
}

func TestTheLimitOfAnAnswerInTheFormatOfItsCaller(t *testing.T) {
	short, long := 50, 9000
	chosen := choice{model: &config.Model{}, rules: config.Rules{Settings: config.ModelSettings{MaxTokens: &short}}}
	if got := chosen.request(chat.Request{MaxCompletionTokens: &long}); *got.MaxCompletionTokens != short || got.MaxTokens != nil {
		t.Errorf("got %+v", got)
	}
	original := &chat.Original{Body: jsontext.Value(`{"max_tokens":9000,"thinking":{"type":"adaptive"}}`)}
	got := chosen.request(chat.Request{Original: original})
	if string(got.Original.Body) != `{"max_tokens":50,"thinking":{"type":"adaptive"}}` || !strings.Contains(string(original.Body), "9000") {
		t.Errorf("got %s, and the caller's is %s", got.Original.Body, original.Body)
	}
}

func TestModelsForCertainRequests(t *testing.T) {
	world := newWorld(t)
	world.document.Keys[0].Application = "support"
	world.rules("a", config.RulesDocument{OnlyFor: []config.ConditionDocument{{About: "label", Label: "region", Values: []string{"south", "west"}}}})
	world.rules("b", config.RulesDocument{OnlyFor: []config.ConditionDocument{{About: "application", Values: []string{"billing"}}}})
	for region, expected := range map[string]string{"south": "a c", "north": "c", "": "c"} {
		question := world.question("team", "auto")
		question.Labels = map[string]string{"region": region}
		if got, problem := chosen(world, question); got != expected || problem != nil {
			t.Errorf("%q: got %q and %v", region, got, problem)
		}
	}

	world.rules("c", config.RulesDocument{OnlyFor: []config.ConditionDocument{{About: "environment", Values: []string{"production"}}}})
	if got, problem := chosen(world, world.question("team", "auto")); problem == nil || problem.Status != http.StatusBadRequest {
		t.Errorf("no model is left, and we got %q and %v", got, problem)
	}
}

func TestAModelThatIsNeverAStandIn(t *testing.T) {
	world := newWorld(t)
	world.rules("a", config.RulesDocument{IsNeverStandIn: true})
	world.rules("b", config.RulesDocument{IsNeverStandIn: true})
	for name, expected := range map[string]string{"auto": "a c", "b": "b c", "c": "c"} {
		if got, problem := chosen(world, world.question("team", name)); got != expected || problem != nil {
			t.Errorf("%s: got %q and %v", name, got, problem)
		}
	}
}

func TestASlowModelGoesToTheEnd(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Routes[0].SlowAfterMs = 2000
		world.says("a", behaviour{firstWord: 4 * time.Second})
		for range 3 {
			if got, _ := chosen(world, world.question("team", "auto")); got != "a b c" {
				t.Errorf("too early: %q", got)
			}
			if _, problem := world.ask(world.question("team", "auto")); problem != nil {
				t.Fatal(problem)
			}
		}
		if got, _ := chosen(world, world.question("team", "auto")); got != "b c a" {
			t.Errorf("after three slow answers: %q", got)
		}
		time.Sleep(6 * time.Minute)
		if got, _ := chosen(world, world.question("team", "auto")); got != "a b c" {
			t.Errorf("later it gets a new chance: %q", got)
		}
	})
}

// pretendConversations remembers in a map.
type pretendConversations map[string]string

func (known pretendConversations) ModelOf(_ context.Context, conversation string) (string, bool) {
	model, isKnown := known[conversation]
	return model, isKnown
}

func (known pretendConversations) Remember(_ context.Context, conversation, model string, _ time.Duration) {
	known[conversation] = model
}

func TestAConversationStaysWithItsModel(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		known := pretendConversations{}
		world.pipeline.conversations = known
		world.document.Routes[0].KeepsModelSeconds = 600
		world.says("a", behaviour{fails: providers.OurMistake})
		ask := func(session string) string {
			question := world.question("team", "auto")
			question.Session = session
			answer, problem := world.ask(question)
			if problem != nil {
				t.Fatal(problem)
			}
			answer.Finish(t.Context())
			return world.asked()
		}
		if got := ask("one"); got != "a b" {
			t.Errorf("at first: %q", got)
		}
		world.says("a", answers) // it is well again, but the conversation is with b now
		if got := ask("one"); got != "b" {
			t.Errorf("the same conversation: %q", got)
		}
		if got := ask("another"); got != "a" {
			t.Errorf("another conversation: %q", got)
		}
		if ask(""); len(known) != 2 {
			t.Errorf("without a session there is nothing to remember: %v", known)
		}
		if known["team/default/one"] != "b" {
			t.Errorf("got %v", known)
		}
	})
}

// A gateway without Redis has no memory for it, and answers all the same.
func TestAConversationThatNobodyCanRemember(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Routes[0].KeepsModelSeconds = 600
		if _, problem := world.ask(world.question("team", "auto")); problem != nil {
			t.Error(problem)
		}
	})
}
