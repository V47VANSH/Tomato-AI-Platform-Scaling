package api

import (
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
)

// modelList is OpenAI's format for GET /v1/models. Tools with a list of models to choose from read it.
type modelList struct {
	Object string        `json:"object"`
	Data   []listedModel `json:"data"`
}

type listedModel struct {
	ID      string `json:"id"`
	Object  string `json:"object"`
	Created int64  `json:"created"` // the SDK wants a number. We do not know when a model was made
	OwnedBy string `json:"owned_by"`
}

// listModels names what this key may put into the field "model": models and routes.
func (server *Server) listModels(exchange *exchange) {
	// Claude Code asks here too. The header with the version of its format tells who is asking.
	exchange.speaksAnthropic = exchange.request.Header.Get("Anthropic-Version") != ""
	caller, problem := auth.Check(exchange.request.Context(), server.settings, server.readProof(exchange), time.Now())
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	list := modelList{Object: "list", Data: []listedModel{}}
	for _, choice := range caller.Key.Choices(time.Now()) {
		if choice.Call != "" {
			continue // a web service. They have a list of their own
		}
		list.Data = append(list.Data, listedModel{ID: choice.Name, Object: "model", OwnedBy: choice.Owner})
	}
	exchange.sendJSON(http.StatusOK, list)
}
