package mockprovider

import (
	"encoding/json"
	"log/slog"
	"net/http"
)

// The four ways a real provider fails. The gateway must react differently to each (docs/architecture-v3.md, "Routing
// and resilience").

// failWithTooManyRequests is a provider whose quota is used up. Retry-After is a number of seconds.
func failWithTooManyRequests(response http.ResponseWriter) {
	response.Header().Set("Retry-After", "1")
	sendError(response, http.StatusTooManyRequests, "rate_limit_error", "rate_limit_exceeded",
		"The mock provider refuses this request, as the model name asked.")
}

// failWithServerError is a provider with a fault of its own.
func failWithServerError(response http.ResponseWriter) {
	sendError(response, http.StatusInternalServerError, "server_error", "internal_error",
		"The mock provider fails on this request, as the model name asked.")
}

// failWithSilence is a provider that accepts a request and never answers. It waits until the caller hangs up.
func failWithSilence(request *http.Request) {
	<-request.Context().Done()
}

// failMidway is a provider that breaks while it is answering: half of the answer, then a cut connection.
func (provider *mockProvider) failMidway(response http.ResponseWriter, request *http.Request, chat chatRequest, reply answer) {
	if chat.Stream {
		half := reply.pieces[:len(reply.pieces)/2]
		if err := provider.sendPieces(request.Context(), response, reply, half); err != nil {
			slog.Info("a stream ended early", "answer", reply.id, "reason", err)
		}
	} else {
		provider.sendHalfOfPlainAnswer(response, reply)
	}

	// Returning normally would end the answer properly. This panic is Go's official way to cut the connection instead,
	// and the server does not report it as a crash. A panic is like an exception that nobody is meant to catch.
	panic(http.ErrAbortHandler)
}

func (provider *mockProvider) sendHalfOfPlainAnswer(response http.ResponseWriter, reply answer) {
	text, err := json.Marshal(buildCompletion(reply))
	if err != nil {
		slog.Error("an answer could not be turned into JSON", "error", err)
		return
	}

	response.Header().Set("Content-Type", "application/json")
	if _, err := response.Write(text[:len(text)/2]); err != nil {
		slog.Info("half an answer could not be sent", "answer", reply.id, "reason", err)
		return
	}
	if err := http.NewResponseController(response).Flush(); err != nil {
		slog.Info("half an answer could not be sent", "answer", reply.id, "reason", err)
	}
}
