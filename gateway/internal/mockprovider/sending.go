package mockprovider

import (
	"encoding/json"
	"log/slog"
	"net/http"
)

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

// sendError sends an error in the OpenAI format.
func sendError(response http.ResponseWriter, status int, errorType, code, message string) {
	sendJSON(response, status, errorAnswer{
		Error: errorDetails{Message: message, Type: errorType, Code: code},
	})
}
