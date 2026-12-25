package api

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"io"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// sendStream passes the pieces on as they come, as "server-sent events": lines "data: {…}" with an empty line after each,
// and "data: [DONE]" at the end.
func (exchange *exchange) sendStream(stream providers.Stream, wantsUsage bool) {
	defer stream.Close()
	exchange.beginStream()

	for {
		chunk, err := stream.Next()
		if err == io.EOF {
			exchange.sendEvent([]byte("[DONE]"))
			return
		}
		if err != nil {
			// Without [DONE], a program knows that the answer is not whole.
			exchange.sendEventJSON(exchange.noteBreak(err).Body())
			return
		}
		if chunk.Usage != nil {
			exchange.noteUsage(*chunk.Usage)
			if !wantsUsage {
				continue
			}
		}
		if !exchange.sendEventJSON(chunk) {
			return
		}
	}
}

func (exchange *exchange) beginStream() {
	header := exchange.response.Header()
	header.Set("Cache-Control", "no-cache")
	header.Set("X-Accel-Buffering", "no") // asks a proxy in front of us to pass each piece on at once
	exchange.begin(http.StatusOK, "text/event-stream")
}

// noteBreak is for an answer that ends too early. The status 200 has left long ago, so an event with this error is all that
// we can still say.
func (exchange *exchange) noteBreak(err error) *chat.Error {
	if refusal, isRefused := errors.AsType[*chat.Error](err); isRefused { // by a policy, in the middle of the answer
		exchange.failure = refusal.Code
		exchange.note("broke_off", refusal.Code)
		return refusal
	}
	exchange.failure = nameBreak(err)
	exchange.note("broke_off", err.Error())
	return chat.Unavailable("The provider broke off in the middle of the answer.", 0)
}

func (exchange *exchange) sendEventJSON(value any) (isDelivered bool) {
	text, err := json.Marshal(value)
	if err != nil {
		exchange.note("broke_off", err.Error())
		return false
	}
	return exchange.sendEvent(text)
}

// sendNamedEvent sends an event with its kind on a line of its own, as the newer formats want it.
func (exchange *exchange) sendNamedEvent(kind string, data jsontext.Value) (isDelivered bool) {
	return exchange.write([]byte("event: " + kind + "\ndata: " + string(data) + "\n\n"))
}

func (exchange *exchange) sendEvent(data []byte) (isDelivered bool) {
	event := make([]byte, 0, len(data)+8)
	event = append(event, "data: "...)
	event = append(event, data...)
	event = append(event, "\n\n"...)
	return exchange.write(event)
}
