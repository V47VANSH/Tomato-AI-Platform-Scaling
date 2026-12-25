// Package mockprovider is a pretend LLM provider for tests.
//
// It speaks the OpenAI format and, for a few models, Anthropic's. It takes a known time to answer, and fails when a request
// asks it to.
package mockprovider

import "net/http"

// mockProvider holds what the functions that answer requests share.
type mockProvider struct {
	settings Settings
	received requestLog
}

// NewServer connects each address to the function that answers it, as routes do in FastAPI.
//
// An http.Handler is anything that can answer an HTTP request.
func NewServer(settings Settings) http.Handler {
	provider := &mockProvider{settings: settings}

	addresses := http.NewServeMux()
	addresses.HandleFunc("GET /health", sayHealthy)
	addresses.HandleFunc("POST /v1/chat/completions", provider.answerChat)
	addresses.HandleFunc("POST /v1/messages", provider.answerMessage)
	addresses.HandleFunc("POST /v1/messages/count_tokens", provider.countMessage)
	addresses.HandleFunc("POST /v1/embeddings", provider.answerTask(embed))
	addresses.HandleFunc("POST /v1/rerank", provider.answerTask(rerank))
	addresses.HandleFunc("POST /v1/moderations", provider.answerTask(moderate))
	addresses.Handle("/mcp", tools())
	addresses.Handle("/mcp-with-key", onlyWithKey(tools()))
	addSignIn(addresses)
	addresses.HandleFunc("GET /mock/requests", provider.showRequests)
	addresses.HandleFunc("DELETE /mock/requests", provider.clearRequests)
	return addresses
}

// sayHealthy answers a health check.
//
// Every function that answers a request receives the same two things: response, to write the answer to, and request.
// The underscore says that this function does not use the request.
func sayHealthy(response http.ResponseWriter, _ *http.Request) {
	sendJSON(response, http.StatusOK, map[string]string{"status": "ok"})
}
