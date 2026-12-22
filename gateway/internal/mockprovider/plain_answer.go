package mockprovider

import (
	"log/slog"
	"net/http"
)

// sendPlainAnswer sends the whole answer as one JSON document, at the moment the last word would be ready.
func (provider *mockProvider) sendPlainAnswer(response http.ResponseWriter, request *http.Request, reply answer) {
	lastWord := reply.usage.CompletionTokens - 1
	if !waitUntil(request.Context(), provider.settings.dueTime(reply.receivedAt, lastWord)) {
		slog.Info("the caller left before the answer was ready", "answer", reply.id)
		return
	}
	sendJSON(response, http.StatusOK, buildCompletion(reply))
}

func buildCompletion(reply answer) chatCompletion {
	return chatCompletion{
		ID:      reply.id,
		Object:  "chat.completion",
		Created: reply.receivedAt.Unix(),
		Model:   reply.model,
		Choices: []completionChoice{{Index: 0, Message: reply.message, FinishReason: reply.finishReason}},
		Usage:   reply.usage,
	}
}
