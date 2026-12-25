package gateway_test

import (
	"io"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

// Models that do not chat: embeddings, reranking, moderation.

// startWithTasks has a model of each kind at two providers, and the route "vectors" over both embedding models.
func startWithTasks(t *testing.T) *platform {
	t.Helper()
	platform := newPlatform(t, manyPlaces, "groq/mock-ok", "groq/mock-embedding", "jina/mock-embedding", "groq/mock-rerank", "groq/mock-moderation")
	document := &platform.document
	kinds := map[string]string{"mock-embedding": "embedding", "mock-rerank": "rerank", "mock-moderation": "moderation"}
	for position := range document.Models {
		if kind, isTask := kinds[document.Models[position].UpstreamName]; isTask {
			document.Models[position].Kind = kind
		}
	}
	document.Routes[0].Targets = document.Routes[0].Targets[:1] // the default route is for chats
	document.Routes = append(document.Routes, config.RouteDocument{ID: "vectors", Name: "vectors", Strategy: "cheapest", Targets: []config.TargetDocument{
		{Model: "groq/mock-embedding", Weight: 1}, {Model: "jina/mock-embedding", Weight: 1},
	}})
	document.Everyone = append(document.Everyone, config.NameDocument{Kind: "route", ID: "vectors", Name: "vectors"})
	platform.startGateway()
	platform.waitUntilReady()
	return platform
}

func (platform *platform) post(path, key, body string, headers ...string) (status int, header http.Header, answer string) {
	platform.t.Helper()
	request, err := http.NewRequestWithContext(platform.t.Context(), http.MethodPost, "http://"+platform.address+path, strings.NewReader(body))
	if err != nil {
		platform.t.Fatal(err)
	}
	request.Header.Set("Authorization", "Bearer "+key)
	for position := 0; position < len(headers); position += 2 {
		request.Header.Set(headers[position], headers[position+1])
	}
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	text, err := io.ReadAll(response.Body)
	if err != nil {
		platform.t.Fatal(err)
	}
	return response.StatusCode, response.Header, string(text)
}

func TestTasksAreAnsweredWithoutPersonalData(t *testing.T) {
	platform := startWithTasks(t)
	for path, testCase := range map[string]struct{ body, expected string }{
		"/v1/embeddings":  {`{"model": "groq/mock-embedding", "input": ["Call 98765 43210", "rice"]}`, `"model":"groq/mock-embedding"`},
		"/v1/rerank":      {`{"model": "groq/mock-rerank", "query": "Who has 98765 43210?", "documents": ["rice", "Ravi has 98765 43210"], "top_n": 1}`, `Ravi has 98765 43210`},
		"/v1/moderations": {`{"model": "groq/mock-moderation", "input": "attack 98765 43210"}`, `"flagged":true`},
	} {
		status, header, answer := platform.post(path, newKey("first"), testCase.body)
		if status != http.StatusOK || !strings.Contains(answer, testCase.expected) || header.Get("X-Tomato-Provider") != "groq" {
			t.Errorf("%s: got %d %s", path, status, answer)
		}
		if _, asked := platform.lastAsked(); strings.Contains(asked, "98765") || !strings.Contains(asked, "[PHONE_1]") {
			t.Errorf("%s: the phone number left the house: %s", path, asked)
		}
	}
	eventually(t, "all three answers are on the bill", func() bool { return len(platform.usage()) == 3 }) // it is written after the answer
	for _, record := range platform.usage() {
		if record.InputTokens == 0 || record.OutputTokens != 0 {
			t.Errorf("got the record %+v", record)
		}
	}
}

func TestOnlyTheSameKindOfModelAnswers(t *testing.T) {
	platform := startWithTasks(t)
	question := `{"model": "MODEL", "input": "rice", "messages": [{"role": "user", "content": "hi"}]}`
	for _, testCase := range []struct {
		path, model string
		status      int
	}{
		{"/v1/embeddings", "vectors", http.StatusOK},
		{"/v1/embeddings", "auto", http.StatusBadRequest}, // there is no default
		{"/v1/embeddings", "default", http.StatusBadRequest},
		{"/v1/embeddings", "groq/mock-ok", http.StatusBadRequest},
		{"/v1/moderations", "groq/mock-embedding", http.StatusBadRequest},
		{"/v1/chat/completions", "vectors", http.StatusBadRequest},
		{"/v1/chat/completions", "groq/mock-embedding", http.StatusBadRequest},
	} {
		if status, _, answer := platform.post(testCase.path, newKey("first"), strings.Replace(question, "MODEL", testCase.model, 1)); status != testCase.status {
			t.Errorf("%s with %s: got %d %s", testCase.path, testCase.model, status, answer)
		}
	}

	// In a route the next provider takes over. A model that was named has nobody behind it.
	status, header, _ := platform.post("/v1/embeddings", newKey("first"), strings.Replace(question, "MODEL", "vectors", 1), "X-Tomato-Chaos", "fail-provider=groq")
	if status != http.StatusOK || header.Get("X-Tomato-Model") != "jina/mock-embedding" || header.Get("X-Tomato-Fallback-Count") != "1" {
		t.Errorf("got %d %v", status, header)
	}
	status, _, _ = platform.post("/v1/embeddings", newKey("first"), strings.Replace(question, "MODEL", "groq/mock-embedding", 1), "X-Tomato-Chaos", "fail-provider=groq")
	if status != http.StatusServiceUnavailable {
		t.Errorf("got %d", status)
	}
}
