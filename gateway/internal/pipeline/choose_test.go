package pipeline

import (
	"encoding/json/jsontext"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/routing"
)

func chosen(world *world, question Question) (string, *chat.Error) {
	choices, problem := world.pipeline.choose(world.t.Context(), question, &story{})
	var list []string
	for _, choice := range choices {
		list = append(list, choice.model.Name)
	}
	return strings.Join(list, " "), problem
}

func TestWhatANameMeans(t *testing.T) {
	cases := []struct {
		team, name, expected string
	}{
		{"team", "auto", "a b c"},      // unknown: the default route
		{"team", "backwards", "c b a"}, // the team's own route
		{"team", "b", "b a c"},         // a model, with the default route behind it
		{"team", "a", "a b c"},         // it never comes twice
		{"team", "mixed", "b"},         // a shared route, without its model for tests
		{"test-team", "mixed", "b pretend"},
		{"test-team", "auto", "pretend"},
		{"test-team", "pretend", "pretend"},
		{"test-team", "b", "b pretend"},
		{"test-team", "backwards", "pretend"}, // a route of another team is unknown
	}
	for _, testCase := range cases {
		world := newWorld(t)
		got, problem := chosen(world, world.question(testCase.team, testCase.name))
		if got != testCase.expected || problem != nil {
			t.Errorf("%s asks for %s: %q and %v, expected %q", testCase.team, testCase.name, got, problem, testCase.expected)
		}
	}
}

func TestNamesThatAreRefused(t *testing.T) {
	cases := []struct {
		name, model string
		tools       bool
		status      int
		reason      string
	}{
		{"a route for tests", "for-tests", false, http.StatusForbidden, `"for-tests"`},
		{"a route without models", "empty", false, http.StatusServiceUnavailable, "switched on"},
		{"tools for a model without", "a", true, http.StatusBadRequest, `model "a" cannot use tools`},
		{"tools for a route without", "without-tools", true, http.StatusBadRequest, `route "without-tools" can use tools`},
	}
	for _, testCase := range cases {
		world := newWorld(t)
		question := world.question("team", testCase.model)
		if testCase.tools {
			question.Request.Tools = []jsontext.Value{jsontext.Value(`{}`)}
		}
		got, problem := chosen(world, question)
		if got != "" || problem == nil || problem.Status != testCase.status || !strings.Contains(problem.Message, testCase.reason) {
			t.Errorf("%s: %q and %v", testCase.name, got, problem)
		}
	}
}

func TestAModelThatSomebodyMayNotUse(t *testing.T) {
	world := newWorld(t)
	things := world.give("team", "a b", "default").Things
	things[1].IsAllowed = false // "b": their team has it, and keeps it for others
	got, problem := chosen(world, world.question("team", "b"))
	if got != "" || problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, `"b"`) {
		t.Errorf("got %q and %v", got, problem)
	}

	// "c" is a model of another team. This caller must not even learn that it exists.
	if got, problem := chosen(world, world.question("team", "c")); got != "a b c" || problem != nil {
		t.Errorf("an unknown name: %q and %v", got, problem)
	}
}

func TestACallerWithoutTheDefaultRoute(t *testing.T) {
	world := newWorld(t)
	world.give("team", "a b", "backwards")
	for name, expected := range map[string]string{
		"a":         "a", // nothing stands behind it
		"backwards": "c b a",
	} {
		if got, problem := chosen(world, world.question("team", name)); got != expected || problem != nil {
			t.Errorf("%s: got %q and %v", name, got, problem)
		}
	}
	got, problem := chosen(world, world.question("team", "auto"))
	if got != "" || problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, `"default"`) {
		t.Errorf("got %q and %v", got, problem)
	}
}

func TestAccessThatEnds(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		inAMinute := time.Now().Add(time.Minute)
		world.give("team", "a", "default").Things[0].EndsAt = &inAMinute
		world.document.Routes[0].Targets[1].EndsAt = &inAMinute // the team of the route loses "b"
		question := world.question("team", "a")
		if got, problem := chosen(world, question); got != "a b c" || problem != nil {
			t.Errorf("before the end: %q and %v", got, problem)
		}
		time.Sleep(time.Minute)
		if got, problem := chosen(world, question); problem == nil || problem.Status != http.StatusForbidden {
			t.Errorf("after the end: %q and %v", got, problem)
		}
		if got, problem := chosen(world, world.question("team", "auto")); got != "a c" || problem != nil {
			t.Errorf("the route after the end: %q and %v", got, problem)
		}
	})
}

func TestARefusalAlsoComesFromAsk(t *testing.T) {
	world := newWorld(t)
	if _, problem := world.ask(world.question("team", "empty")); problem == nil || problem.RetryAfter != 30*time.Second {
		t.Errorf("got %+v", problem)
	}
}

func TestToolsLeaveOutModelsWithoutThem(t *testing.T) {
	world := newWorld(t)
	question := world.question("team", "auto")
	question.Request.Tools = []jsontext.Value{jsontext.Value(`{}`)}
	if got, problem := chosen(world, question); got != "b c" || problem != nil {
		t.Errorf("got %q and %v", got, problem)
	}
}

func TestTheSpeedOfNowCounts(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Routes[0].Strategy = "fastest"
		for name, speed := range map[string]time.Duration{"a": 3, "b": 1, "c": 2} {
			world.pipeline.speeds.Add(name, time.Now(), speed*time.Second)
		}
		if got, _ := chosen(world, world.question("team", "auto")); got != "b c a" {
			t.Errorf("got %q", got)
		}
	})
}

func TestTheEstimate(t *testing.T) {
	read := func(text string) chat.Request {
		request, problem := chat.ReadRequest([]byte(text))
		if problem != nil {
			t.Fatal(problem)
		}
		return request
	}
	cases := []struct {
		text     string
		expected routing.Needs
	}{
		// "12345678" with its quotes is 10 bytes, so 2 tokens and a half, which counts as 3. Fields that we do not know count with their names.
		{`{"model":"x","messages":[{"role":"user","content":"12345678"}]}`, routing.Needs{InputTokens: 3, OutputTokens: 500}},
		{`{"model":"x","messages":[{"role":"user","content":"12345678"},{"role":"user","content":"12345678"}],"max_tokens":9}`,
			routing.Needs{InputTokens: 5, OutputTokens: 9}},
		{`{"model":"x","messages":[{"role":"user","content":"12345678","name":"abc"}],"max_tokens":9,"max_completion_tokens":8}`,
			routing.Needs{InputTokens: 6, OutputTokens: 8}},
		{`{"model":"x","messages":[{"role":"user","content":"12345678"}],"tools":[{"a":1234}],"response_format":{"type":"json_schema"}}`,
			routing.Needs{Tools: true, JSONSchema: true, InputTokens: 5, OutputTokens: 500}},
	}
	for _, testCase := range cases {
		if got := estimateNeeds(read(testCase.text)); got != testCase.expected {
			t.Errorf("%s:\ngot %+v, expected %+v", testCase.text, got, testCase.expected)
		}
	}
}
