package api

import (
	"io"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/responses"
)

// answerResponses serves POST /v1/responses, OpenAI's newer format. An answer repeats much of its question, so both functions
// that write it need what the first one has read.
func (server *Server) answerResponses(asking *exchange) {
	answer := responses.Answer{ID: asking.id}
	server.answerIn(dialect{
		read: func(_ *exchange, body []byte) (request chat.Request, problem *chat.Error) {
			request, answer.Asked, problem = responses.ReadQuestion(body)
			return request, problem
		},
		sendWhole: func(exchange *exchange, found pipeline.Answer) {
			answer.Model = found.Model.Name
			exchange.sendJSON(http.StatusOK, answer.WriteWhole(*found.Whole))
		},
		send: func(exchange *exchange, found pipeline.Answer, _ chat.Request) {
			answer.Model = found.Model.Name
			exchange.sendResponseStream(found, &answer)
		},
	}, asking)
}

func (exchange *exchange) sendResponseStream(found pipeline.Answer, answer *responses.Answer) {
	defer found.Stream.Close()
	exchange.beginStream()
	for {
		piece, err := found.Stream.Next()
		if err == io.EOF {
			return
		}
		if err != nil {
			event := answer.Fail(exchange.noteBreak(err))
			exchange.sendNamedEvent(event.Type, event.Data)
			return
		}
		if piece.Usage != nil {
			exchange.noteUsage(*piece.Usage)
		}
		for _, event := range answer.Write(piece) {
			if !exchange.sendNamedEvent(event.Type, event.Data) {
				return
			}
		}
	}
}
