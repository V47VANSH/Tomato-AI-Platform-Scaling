package tools

import (
	"encoding/json/v2"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/limits"
)

// controlPlane answers questions for reports, and keeps the last one.
type controlPlane struct {
	asked  reportQuestion
	status int
	answer string
}

func (plane *controlPlane) ServeHTTP(response http.ResponseWriter, request *http.Request) {
	if request.URL.Path != "/internal/reports" || request.Header.Get("Authorization") != "Bearer the-token" {
		response.WriteHeader(http.StatusTeapot)
		return
	}
	_ = json.UnmarshalRead(request.Body, &plane.asked)
	response.WriteHeader(plane.status)
	_, _ = response.Write([]byte(plane.answer))
}

func startWithReports(t *testing.T) (*world, *controlPlane) {
	t.Helper()
	plane := &controlPlane{status: http.StatusOK, answer: `{"text": "Refunds spent 12.5", "is_mistake": false}`}
	server := httptest.NewServer(plane)
	t.Cleanup(server.Close)
	return start(t, func(world *world) { world.reports = server.URL }), plane
}

func textIn(result *mcp.CallToolResult) string { return result.Content[0].(*mcp.TextContent).Text }

func TestAnAssistantReadsReports(t *testing.T) {
	world, plane := startWithReports(t)
	session, err := world.connect(t, "tomato", reportKey)
	if err != nil {
		t.Fatal(err)
	}
	list, err := session.ListTools(t.Context(), nil)
	if err != nil {
		t.Fatal(err)
	}
	var names []string
	for _, tool := range list.Tools {
		names = append(names, tool.Name)
		if !tool.Annotations.ReadOnlyHint {
			t.Errorf("%s does not say that it only reads", tool.Name)
		}
	}
	slices.Sort(names)
	if !slices.Equal(names, []string{"delay_and_errors", "spend_and_usage"}) {
		t.Errorf("it sees %v", names)
	}

	result := world.callWith(t, reportKey, "tomato", "spend_and_usage", map[string]any{"from": "yesterday", "by": "team"})
	if result.IsError || textIn(result) != "Refunds spent 12.5" {
		t.Errorf("the report is %q", textIn(result))
	}
	if plane.asked.Key != reportKey || plane.asked.Report != "spend_and_usage" || !strings.Contains(string(plane.asked.Arguments), `"yesterday"`) {
		t.Errorf("we asked %+v", plane.asked)
	}
	trace := world.traces[0]
	if trace.Kind != "tool" || trace.Route != "tomato" || trace.TeamID != "ours" {
		t.Errorf("the trace is %+v", trace)
	}
	if written, _ := json.Marshal(world.traces); strings.Contains(string(written), reportKey) {
		t.Error("the key is in the trace")
	}
	if want := []string{"4/tools"}; !slices.Equal(world.limiter.names, want) {
		t.Errorf("counted as %v", world.limiter.names)
	}
}

func TestReportsThatDoNotWork(t *testing.T) {
	world, plane := startWithReports(t)
	ask := func() *mcp.CallToolResult {
		return world.callWith(t, reportKey, "tomato", "delay_and_errors", map[string]any{"by": "model"})
	}
	plane.answer = `{"text": "That day is still to come.", "is_mistake": true}`
	if result := ask(); !result.IsError || !strings.Contains(textIn(result), "still to come") {
		t.Errorf("a mistake reads %q", textIn(result))
	}
	plane.answer = `no JSON`
	if result := ask(); !result.IsError {
		t.Errorf("nonsense reads %q", textIn(result))
	}
	plane.status, plane.answer = http.StatusUnauthorized, `{"text": "x"}`
	if result := ask(); !result.IsError || strings.Contains(textIn(result), "x\n") {
		t.Errorf("a refusal reads %q", textIn(result))
	}
	world.limiter.refusal = &limits.Refusal{}
	plane.asked = reportQuestion{}
	if result := ask(); !result.IsError || plane.asked.Key != "" {
		t.Errorf("over the limit it reads %q", textIn(result))
	}
}

func TestARoleWithoutReportKeysClosesOurServer(t *testing.T) {
	world := start(t, func(world *world) { world.rights = []string{"tools.use"} })
	if _, err := world.connect(t, "tomato", reportKey); err == nil {
		t.Error("somebody without the right came in")
	}
}
