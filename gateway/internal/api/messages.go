package api

import (
	"io"
	"net/http"
	"strings"

	"tomato-ai-platform/gateway/internal/anthropic"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
)

// This file is for callers who speak Anthropic's format, such as Claude Code (docs/decisions/0043).

var anthropicMessages = dialect{
	read: func(exchange *exchange, body []byte) (chat.Request, *chat.Error) {
		return anthropic.ReadQuestion(body, headersOfFormat(exchange.request.Header))
	},
	sendWhole: func(exchange *exchange, answer pipeline.Answer) {
		exchange.sendJSON(http.StatusOK, anthropic.WriteAnswer(*answer.Whole, answer.Model.Name))
	},
	send: func(exchange *exchange, answer pipeline.Answer, _ chat.Request) {
		exchange.sendMessageStream(answer)
	},
}

// answerMessages serves POST /v1/messages.
func (server *Server) answerMessages(exchange *exchange) {
	exchange.speaksAnthropic = true
	server.answerIn(anthropicMessages, exchange)
}

// headersOfFormat returns the headers that go on to a provider who speaks the format: all that begin with "anthropic-",
// because new ones come with new abilities. One stays here: it would choose whose account at Anthropic pays.
func headersOfFormat(header http.Header) map[string]string {
	chosen := map[string]string{}
	for name, values := range header {
		if strings.HasPrefix(name, "Anthropic-") && name != "Anthropic-Workspace-Id" {
			chosen[name] = strings.Join(values, ",")
		}
	}
	return chosen
}

// sendMessageStream passes an answer on, event by event.
func (exchange *exchange) sendMessageStream(answer pipeline.Answer) {
	defer answer.Stream.Close()
	exchange.beginStream()
	writer := anthropic.Writer{Model: answer.Model.Name}
	for {
		piece, err := answer.Stream.Next()
		if err == io.EOF {
			return
		}
		if err != nil {
			exchange.sendNamedEvent(anthropic.ErrorEvent(exchange.noteBreak(err), exchange.id))
			return
		}
		if piece.Usage != nil {
			exchange.noteUsage(*piece.Usage)
		}
		for _, event := range writer.Write(piece) {
			if !exchange.sendNamedEvent(event) {
				return
			}
		}
	}
}

func (exchange *exchange) sendNamedEvent(event anthropic.Event) (isDelivered bool) {
	return exchange.write([]byte("event: " + event.Type + "\ndata: " + string(event.Data) + "\n\n"))
}

func anthropicCount(exchange *exchange, body []byte) (chat.Request, *chat.Error) {
	return anthropic.ReadCount(body, headersOfFormat(exchange.request.Header))
}

// countTokens serves POST /v1/messages/count_tokens.
func (server *Server) countTokens(exchange *exchange) {
	exchange.speaksAnthropic = true
	caller, leave, problem := server.enter(exchange)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer leave()
	question, problem := readQuestion(exchange, caller, anthropicCount)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	tokens, problem := server.pipeline.CountTokens(exchange.request.Context(), question)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	exchange.sendJSON(http.StatusOK, map[string]int{"input_tokens": tokens})
}
