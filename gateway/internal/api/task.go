package api

import (
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/tasks"
)

// answerTask serves POST /v1/embeddings, /v1/rerank and /v1/moderations. Their answers are always whole.
func (server *Server) answerTask(task chat.Task) func(*exchange) {
	format := dialect{
		read: func(_ *exchange, body []byte) (chat.Request, *chat.Error) { return tasks.ReadQuestion(task, body) },
		sendWhole: func(exchange *exchange, answer pipeline.Answer) {
			exchange.sendJSON(http.StatusOK, tasks.WriteAnswer(task, *answer.Whole, answer.Model.Name))
		},
	}
	return func(exchange *exchange) { server.answerIn(format, exchange) }
}
