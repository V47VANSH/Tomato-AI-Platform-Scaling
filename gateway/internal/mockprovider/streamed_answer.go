package mockprovider

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
)

// A streamed answer uses server-sent events: lines that start with "data: ", each followed by an empty line. Every
// event is one chunk of JSON, and the last one is the word [DONE].

var errCallerLeft = errors.New("the caller left")

// sendStreamedAnswer sends the answer word by word, each at its own time.
func (provider *mockProvider) sendStreamedAnswer(response http.ResponseWriter, request *http.Request, reply answer, includeUsage bool) {
	err := provider.sendPieces(request.Context(), response, reply, reply.pieces)
	if err == nil {
		err = sendEnding(response, reply, includeUsage)
	}
	if err != nil {
		slog.Info("a stream ended early", "answer", reply.id, "reason", err)
	}
}

// sendPieces sends the given pieces of the answer. They are an argument of their own so that a failure can send only
// some of them.
func (provider *mockProvider) sendPieces(ctx context.Context, response http.ResponseWriter, reply answer, pieces []messagePiece) error {
	response.Header().Set("Content-Type", "text/event-stream")
	response.Header().Set("Cache-Control", "no-cache")

	for number, piece := range pieces {
		if !waitUntil(ctx, provider.settings.dueTime(reply.receivedAt, number)) {
			return errCallerLeft
		}
		if err := sendChunk(response, buildChunk(reply, piece, nil)); err != nil {
			return err
		}
	}
	return nil
}

// sendEnding sends what follows the last word: why the answer ended, the token count if it was asked for, and [DONE].
func sendEnding(response http.ResponseWriter, reply answer, includeUsage bool) error {
	if err := sendChunk(response, buildChunk(reply, messagePiece{}, &reply.finishReason)); err != nil {
		return err
	}

	if includeUsage {
		// In OpenAI's format this chunk has an empty list of choices.
		usageChunk := buildChunk(reply, messagePiece{}, nil)
		usageChunk.Choices = []chunkChoice{}
		usageChunk.Usage = &reply.usage
		if err := sendChunk(response, usageChunk); err != nil {
			return err
		}
	}
	return sendEvent(response, "[DONE]")
}

func buildChunk(reply answer, piece messagePiece, finishReason *string) chatChunk {
	return chatChunk{
		ID:      reply.id,
		Object:  "chat.completion.chunk",
		Created: reply.receivedAt.Unix(),
		Model:   reply.model,
		Choices: []chunkChoice{{Index: 0, Delta: piece, FinishReason: finishReason}},
	}
}

func sendChunk(response http.ResponseWriter, chunk chatChunk) error {
	text, err := json.Marshal(chunk)
	if err != nil {
		return fmt.Errorf("a chunk could not be turned into JSON: %w", err)
	}
	return sendEvent(response, string(text))
}

func sendEvent(response http.ResponseWriter, data string) error {
	if _, err := fmt.Fprintf(response, "data: %s\n\n", data); err != nil {
		return err
	}
	// Without Flush, the server would collect several small events and send them together.
	return http.NewResponseController(response).Flush()
}
