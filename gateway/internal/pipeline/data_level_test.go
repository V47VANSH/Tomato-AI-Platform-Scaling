package pipeline

import (
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

func TestOnlyModelsThatMayGetTheDataAreAsked(t *testing.T) {
	world := newWorld(t)
	for position, level := range []config.DataLevel{config.Internal, config.Confidential, config.Restricted} {
		world.document.Providers[position].DataLevel = string(level) // of a, b and c
	}
	for _, testCase := range []struct {
		name     string
		level    config.DataLevel
		expected string
	}{
		{"auto", config.Public, "a b c"},
		{"auto", config.Internal, "a b c"},
		{"auto", config.Confidential, "b c"},
		{"auto", config.Restricted, "c"},
		{"b", config.Confidential, "b c"}, // also what stands behind a named model
		{"backwards", config.Confidential, "c b"},
	} {
		question := world.question("team", testCase.name)
		question.DataLevel = testCase.level
		if got, problem := chosen(world, question); got != testCase.expected || problem != nil {
			t.Errorf("%s with %s data: got %q and %v, expected %q", testCase.name, testCase.level, got, problem, testCase.expected)
		}
	}

	for name, level := range map[string]config.DataLevel{
		"a":             config.Confidential, // whoever names a model wants this one, and must hear why not
		"without-tools": config.Confidential, // a route with nothing but a
		"auto":          "",                  // somebody forgot to set it
	} {
		question := world.question("team", name)
		question.DataLevel = level
		_, problem := world.ask(question)
		if problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, "less sensitive") {
			t.Errorf("%s with %q data: got %v", name, level, problem)
		}
	}
	if asked := world.asked(); asked != "" {
		t.Errorf("%s got data that is too sensitive", asked)
	}
}
