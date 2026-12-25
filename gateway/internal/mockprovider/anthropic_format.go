package mockprovider

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// This file is the same pretend provider in Anthropic's format. It always streams, because the gateway always asks for that.

// messageRequest holds the parts of a request that change the answer.
type messageRequest struct {
	Model    string           `json:"model"`
	Messages []requestMessage `json:"messages"`
	Tools    []struct {
		Name string `json:"name"`
	} `json:"tools"`
}

// mockSignature looks like the code with which Anthropic proves that a thought is its own.
const mockSignature = "bW9jay1zaWduYXR1cmUtb2YtYS10aG91Z2h0LXdoaWNoLW11c3QtY29tZS1iYWNrLXVuY2hhbmdlZA=="

// refusedField is how Anthropic refuses a field that it does not know. Claude Code looks for these words.
const refusedField = "context_management: Extra inputs are not permitted"

// tokensFromCache is what every question pretends to have in the provider's cache.
const tokensFromCache = 1000

func (provider *mockProvider) answerMessage(response http.ResponseWriter, request *http.Request) {
	receivedAt := time.Now()
	message, isRead := provider.readMessage(response, request, receivedAt)
	if !isRead {
		return
	}
	switch message.Model {
	case "mock-ok":
		provider.streamMessage(response, request, message, splitIntoPieces(answerText), receivedAt)
	case "mock-echo":
		provider.streamMessage(response, request, message, cut(lastText(message), 5), receivedAt)
	case "mock-tool-call":
		provider.streamMessage(response, request, message, nil, receivedAt)
	case "mock-refuses":
		sendMessageError(response, http.StatusBadRequest, "invalid_request_error", refusedField)
	case "mock-error-500":
		sendMessageError(response, 529, "overloaded_error", "Overloaded")
	default:
		sendMessageError(response, http.StatusNotFound, "not_found_error", "model: "+message.Model)
	}
}

func (provider *mockProvider) countMessage(response http.ResponseWriter, request *http.Request) {
	if message, isRead := provider.readMessage(response, request, time.Now()); isRead {
		sendJSON(response, http.StatusOK, map[string]int{"input_tokens": len(strings.Fields(lastText(message)))})
	}
}

func (provider *mockProvider) readMessage(response http.ResponseWriter, request *http.Request, receivedAt time.Time) (messageRequest, bool) {
	body, err := io.ReadAll(http.MaxBytesReader(response, request.Body, largestBody))
	var message messageRequest
	if err != nil || json.Unmarshal(body, &message) != nil || len(message.Messages) == 0 {
		sendMessageError(response, http.StatusBadRequest, "invalid_request_error", "the request cannot be read")
		return message, false
	}
	provider.received.add(request.Header, body, receivedAt)
	if request.Header.Get("anthropic-version") == "" {
		sendMessageError(response, http.StatusBadRequest, "invalid_request_error", "anthropic-version: header is required")
		return message, false
	}
	return message, true
}

func lastText(message messageRequest) string {
	return strings.TrimSpace(message.Messages[len(message.Messages)-1].text())
}

// cut makes pieces of a few letters, so that a word arrives in two halves.
func cut(text string, length int) []messagePiece {
	var pieces []messagePiece
	letters := []rune(text)
	for begin := 0; begin < len(letters); begin += length {
		pieces = append(pieces, messagePiece{Content: string(letters[begin:min(begin+length, len(letters))])})
	}
	return pieces
}

// streamMessage sends a thought, the words, and a call of the first tool if there are no words.
func (provider *mockProvider) streamMessage(response http.ResponseWriter, request *http.Request, message messageRequest, words []messagePiece, receivedAt time.Time) {
	response.Header().Set("Content-Type", "text/event-stream")
	send := func(kind, fields string) {
		// If the caller has left, there is nobody to tell.
		_, _ = fmt.Fprintf(response, "event: %s\ndata: {\"type\":%q%s}\n\n", kind, kind, fields)
		_ = http.NewResponseController(response).Flush()
	}
	send("message_start", fmt.Sprintf(`,"message":{"id":"msg_mock","type":"message","role":"assistant","content":[],"model":%q,"stop_reason":null,"stop_sequence":null,`+
		`"usage":{"input_tokens":%d,"cache_creation_input_tokens":0,"cache_read_input_tokens":%d,"output_tokens":1}}`,
		message.Model, len(strings.Fields(lastText(message))), tokensFromCache))
	send("content_block_start", `,"index":0,"content_block":{"type":"thinking","thinking":"","signature":""}`)
	send("content_block_delta", fmt.Sprintf(`,"index":0,"delta":{"type":"signature_delta","signature":%q}`, mockSignature))
	send("content_block_stop", `,"index":0`)
	send("ping", "")

	reason, tokens := "end_turn", len(words)
	if words == nil && len(message.Tools) > 0 {
		reason, tokens = "tool_use", len(toolArgumentPieces)
		send("content_block_start", fmt.Sprintf(`,"index":1,"content_block":{"type":"tool_use","id":"toolu_mock","name":%q,"input":{}}`, message.Tools[0].Name))
		for _, piece := range toolArgumentPieces {
			send("content_block_delta", fmt.Sprintf(`,"index":1,"delta":{"type":"input_json_delta","partial_json":%q}`, piece))
		}
	} else {
		send("content_block_start", `,"index":1,"content_block":{"type":"text","text":""}`)
		for number, word := range words {
			if !waitUntil(request.Context(), provider.settings.dueTime(receivedAt, number)) {
				return
			}
			text, _ := json.Marshal(word.Content) // a text can always be written
			send("content_block_delta", fmt.Sprintf(`,"index":1,"delta":{"type":"text_delta","text":%s}`, text))
		}
	}
	send("content_block_stop", `,"index":1`)
	send("message_delta", fmt.Sprintf(`,"delta":{"stop_reason":%q,"stop_sequence":null},"usage":{"output_tokens":%d}`, reason, tokens))
	send("message_stop", "")
}

func sendMessageError(response http.ResponseWriter, status int, kind, message string) {
	sendJSON(response, status, map[string]any{"type": "error", "error": map[string]string{"type": kind, "message": message}})
}
