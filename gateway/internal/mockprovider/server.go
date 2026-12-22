// Package mockprovider is a pretend LLM provider for tests.
//
// It speaks the OpenAI format, takes a known time to answer, and fails when a request asks it to.
package mockprovider

import (
	"encoding/json"
	"log/slog"
	"net/http"
)

// NewServer connects each address to the function that answers it, as routes do in FastAPI.
//
// An http.Handler is anything that can answer an HTTP request.
func NewServer(settings Settings) http.Handler {
	addresses := http.NewServeMux()
	addresses.HandleFunc("GET /health", sayHealthy)
	return addresses
}

// sayHealthy answers a health check.
//
// Every function that answers a request receives the same two things: response, to write the answer to, and request.
// The underscore says that this function does not use the request.
func sayHealthy(response http.ResponseWriter, _ *http.Request) {
	sendJSON(response, http.StatusOK, map[string]string{"status": "ok"})
}

// sendJSON sends any value as a JSON answer. "any" accepts every type.
func sendJSON(response http.ResponseWriter, status int, value any) {
	response.Header().Set("Content-Type", "application/json")
	response.WriteHeader(status)

	err := json.NewEncoder(response).Encode(value)
	if err != nil {
		// The status is already sent, so the caller cannot be told. Usually the caller has gone away.
		slog.Warn("an answer could not be sent", "error", err)
	}
}
