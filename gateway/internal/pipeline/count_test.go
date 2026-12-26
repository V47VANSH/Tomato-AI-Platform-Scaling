package pipeline

import (
	"context"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/anthropic"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

func (provider *pretendProvider) CountTokens(_ context.Context, request chat.Request) (int, error) {
	provider.all.got = append(provider.all.got, request)
	if now := provider.all.scripts[request.Model][0]; now.fails != "" {
		return 0, &providers.Failure{Kind: now.fails, Provider: provider.name, Explanation: now.explains, Status: now.status}
	}
	return 12, nil
}

// To be counted, a text leaves the house like any other. So everything that keeps it back counts here too.
func TestWhatMayNotLeaveIsNotCounted(t *testing.T) {
	const user = `{"role": "user", "content": "Is basil fine? Call 98765 43210"}`
	for name, test := range map[string]struct {
		change func(*world)
		sent   string // empty: nothing leaves
		status int
	}{
		"without a policy": {func(*world) {}, `Is basil fine? Call [PHONE_1]`, http.StatusOK},
		"a policy refuses it": {func(world *world) {
			world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}}, config.PolicyDocument{Places: []string{"question"}})
		}, "", http.StatusBadRequest},
		"a policy hides a part of it": {func(world *world) {
			world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}, WhenFound: "hide"}, config.PolicyDocument{Places: []string{"question"}})
		}, `Is [REMOVED] fine? Call [PHONE_1]`, http.StatusOK},
		"the team sends no personal data": {func(world *world) { world.document.Teams[0].PIIMode = "block" }, "", http.StatusBadRequest},
		// Asking somebody else costs money, and counting is free. So there is no number.
		"somebody else has to look at it": {func(world *world) {
			world.addOutsider("web", service(), config.PolicyDocument{Places: []string{"question"}})
		}, "", http.StatusNotFound},
		"somebody else looks at the answer": {func(world *world) {
			world.addOutsider("web", service(), config.PolicyDocument{Places: []string{"answer"}})
		}, `Is basil fine? Call [PHONE_1]`, http.StatusOK},
	} {
		world := newWorld(t)
		test.change(world)
		tokens, problem := world.pipeline.CountTokens(t.Context(), world.saying(user))
		status := http.StatusOK
		if problem != nil {
			status = problem.Status
		}
		if status != test.status || (tokens == 12) != (test.status == http.StatusOK) {
			t.Errorf("%s: got %d and %v", name, tokens, problem)
		}
		if got := world.providers.got; (len(got) == 1) != (test.sent != "") || len(got) == 1 && !strings.Contains(string(got[0].Messages[0].Content), test.sent) {
			t.Errorf("%s: the provider got %+v", name, got)
		}
	}
}

func TestSensitiveDataIsNotCountedElsewhere(t *testing.T) {
	world := newWorld(t)
	question := world.question("team", "a")
	question.DataLevel = config.Confidential
	if _, problem := world.pipeline.CountTokens(t.Context(), question); problem == nil || problem.Status != http.StatusForbidden || len(world.providers.got) != 0 {
		t.Errorf("got %v", problem)
	}
}

func TestAProviderDoesNotCount(t *testing.T) {
	for kind, expected := range map[providers.FailureKind]struct {
		status int
		words  string
	}{
		providers.CallersMistake: {http.StatusBadRequest, "too many pictures"},
		providers.CallerLeft:     {StatusCallerLeft, "hung up"},
		providers.ServerError:    {http.StatusServiceUnavailable, "cannot be counted at the moment"},
	} {
		world := newWorld(t)
		world.says("a", behaviour{fails: kind, explains: "too many pictures", status: http.StatusBadRequest})
		_, problem := world.pipeline.CountTokens(t.Context(), world.question("team", "a"))
		if problem == nil || problem.Status != expected.status || !strings.Contains(problem.Message+problem.Quote, expected.words) {
			t.Errorf("%s: got %+v", kind, problem)
		}
	}
}

// Claude Code speaks Anthropic's format, and there the provider gets the original body.
func TestTheOriginalIsCountedWithoutWhatAPolicyHides(t *testing.T) {
	world := newWorld(t)
	world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}, WhenFound: "hide"}, config.PolicyDocument{Places: []string{"question"}})
	question := world.question("team", "a")
	request, problem := anthropic.ReadCount([]byte(`{"model": "a", "messages": [{"role": "user", "content": "Is basil fine? Call 98765 43210"}]}`), nil)
	if problem != nil {
		t.Fatal(problem)
	}
	question.Request = request
	if _, problem := world.pipeline.CountTokens(t.Context(), question); problem != nil {
		t.Fatal(problem)
	}
	if body := string(world.providers.got[0].Original.Body); !strings.Contains(body, "Is [REMOVED] fine? Call [PHONE_1]") {
		t.Errorf("the provider got %s", body)
	}
}
