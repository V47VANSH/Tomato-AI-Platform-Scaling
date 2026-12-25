package tools

import (
	"encoding/json/v2"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestASearchInOurDocuments(t *testing.T) {
	var asked searchQuestion
	status := http.StatusOK
	runtime := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		if request.URL.Path != "/internal/knowledge/search" || request.Header.Get("Authorization") != "Bearer the-token" {
			t.Errorf("we asked %s with %q", request.URL.Path, request.Header.Get("Authorization"))
		}
		if err := json.UnmarshalRead(request.Body, &asked); err != nil {
			t.Error(err)
		}
		response.WriteHeader(status)
		_, _ = response.Write([]byte(`{"text": "[3f9a2c] Cold food is refunded in full.", "count": 1}`))
	}))
	defer runtime.Close()
	world := start(t, func(world *world) { world.runtime = runtime.URL })

	text, isError := world.call(t, "policies", "search", map[string]any{"question": "Cold food of asha@example.com?"})
	if isError || !strings.Contains(text, "in full") {
		t.Errorf("the search said %q", text)
	}
	if asked.BaseID != "policies" || asked.TeamID != "ours" || asked.Question != "Cold food of asha@example.com?" {
		t.Errorf("we asked %+v", asked)
	}
	if strings.Contains(asked.QuestionToKeep, "asha") || !strings.Contains(asked.QuestionToKeep, "Cold food") {
		t.Errorf("what is kept is %q", asked.QuestionToKeep)
	}

	if text, isError = world.call(t, "policies", "search", map[string]any{"question": ""}); !isError || !strings.Contains(text, "question") {
		t.Errorf("without a question it said %q", text)
	}
	status = http.StatusNotFound
	if text, isError = world.call(t, "policies", "search", map[string]any{"question": "x"}); !isError {
		t.Errorf("the runtime refused, and the search said %q", text)
	}
	if _, err := world.connect(t, "policies", strangeKey); err == nil {
		t.Error("another team came in")
	}
}
