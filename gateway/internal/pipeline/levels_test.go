package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// pretendLevels is a Redis that can be away.
type pretendLevels struct {
	noted  map[string][]string
	isAway bool
}

var errAway = errors.New("the store is away")

func (levels *pretendLevels) NoteLevel(_ context.Context, names []string, level string, lasts time.Duration) error {
	if levels.isAway {
		return errAway
	}
	if lasts != 720*time.Hour { // a month
		return fmt.Errorf("it is forgotten after %s", lasts)
	}
	for _, name := range names {
		levels.noted[name] = append(levels.noted[name], level)
	}
	return nil
}

func (levels *pretendLevels) NotedLevels(_ context.Context, names []string) ([]string, error) {
	if levels.isAway {
		return nil, errAway
	}
	var found []string
	for _, name := range names {
		found = append(found, levels.noted[name]...)
	}
	return found, nil
}

// noPerson makes fingerprints, and nobody can be asked.
type noPerson struct{ Approvals }

func (noPerson) Fingerprint(text string) string { return "fingerprint of " + text }

// withContracts gives a world a tool that says confidential things. Of the models, only c may read them.
func withContracts(t *testing.T) (*world, *pretendLevels) {
	t.Helper()
	world, levels := newWorld(t), &pretendLevels{noted: map[string][]string{}}
	world.document.Providers[2].DataLevel = "confidential"
	confidential := config.Confidential
	world.document.ToolServers = []config.ToolServerDocument{{Name: "contracts", DataLevel: "internal", ResultLevel: &confidential}}
	world.pipeline = New(Parts{PlacesPerModel: 100, Limiter: world.limiter, Book: world.book, Approvals: noPerson{}, Levels: levels})
	return world, levels
}

// read lets a tool say something in a conversation.
func (world *world) read(team, session string, says ...string) (ToolResult, *chat.Error) {
	question := world.question(team, "auto")
	server := &config.ToolServer{Name: "contracts", DataLevel: config.Internal, ResultLevel: config.Confidential}
	result, _, problem := world.pipeline.UseTool(world.t.Context(), ToolQuestion{
		ID: "call", Caller: question.Caller, Tool: config.OfferedTool{Name: "read", Tool: &config.Tool{Name: "read", Server: server, Effect: config.Reads}},
		Arguments: jsontext.Value("{}"), ArrivedAt: time.Now(), Session: session, DataLevel: config.Internal,
	}, func(context.Context, jsontext.Value) (ToolResult, error) { return ToolResult{Texts: says}, nil })
	return result, problem
}

// wouldAsk goes the whole way of a question, up to the first model.
func wouldAsk(world *world, question Question) (string, *chat.Error) {
	found := world.pipeline.Explain(world.t.Context(), question)
	var names []string
	for _, outlook := range found.Outlooks {
		if outlook.IsAsked {
			names = append(names, outlook.Model.Name)
		}
	}
	return strings.Join(names, " "), found.Refusal
}

func TestWhatASensitiveToolSaidOnlyGoesToSomeModels(t *testing.T) {
	world, _ := withContracts(t)
	if _, problem := world.read("team", "monday", "We pay 40 rupees.", "Until March."); problem != nil {
		t.Fatal(problem)
	}
	inParts, err := json.Marshal([]map[string]string{{"type": "text", "text": " We pay 40 rupees.\n"}})
	if err != nil {
		t.Fatal(err)
	}
	for _, testCase := range []struct {
		name, team, session, role, content string
		expected                           string
	}{
		{"nothing of it", "team", "", "tool", `"Something else"`, "a b c"},
		{"in the same conversation", "team", "monday", "user", `"And now?"`, "c"},
		{"another team has a conversation with this name", "test-team", "monday", "user", `"And now?"`, "pretend"},
		{"without the name of the conversation", "team", "", "tool", `"We pay 40 rupees."`, "c"},
		{"in another form", "team", "", "tool", string(inParts), "c"},
		{"all texts as one", "team", "", "tool", `"We pay 40 rupees.\nUntil March."`, "c"},
	} {
		question := world.question(testCase.team, "auto")
		question.Session = testCase.session
		question.Request.Messages = []chat.Message{{Role: testCase.role, Content: jsontext.Value(testCase.content)}}
		if got, problem := wouldAsk(world, question); got != testCase.expected || problem != nil {
			t.Errorf("%s: %q was chosen, with the problem %v", testCase.name, got, problem)
		}
	}

	question := world.question("team", "a")
	question.Session = "monday"
	if _, problem := world.ask(question); problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, "a tool has said") {
		t.Errorf("a model that may not read it said %v", problem)
	}
	if _, problem := world.read("team", "monday", "More"); problem == nil || problem.Status != http.StatusForbidden {
		t.Errorf("now nothing of the conversation may go to a tool for internal data, but got %v", problem)
	}
}

func TestWithoutRedisSensitiveThingsStayWhereTheyAre(t *testing.T) {
	world, levels := withContracts(t)
	levels.isAway = true
	if result, problem := world.read("team", "", "We pay 40 rupees."); problem == nil || slices.Contains(result.Texts, "We pay 40 rupees.") {
		t.Errorf("nobody could note the level, and we gave out %v", result)
	}
	question := world.question("team", "auto")
	question.Session = ""
	if got, _ := wouldAsk(world, question); got != "a b c" {
		t.Errorf("a question that has nothing to do with tools went to %q", got)
	}
	question.Session = "monday"
	if got, _ := wouldAsk(world, question); got != "c" {
		t.Errorf("a conversation about which nobody knows anything went to %q", got)
	}
}
