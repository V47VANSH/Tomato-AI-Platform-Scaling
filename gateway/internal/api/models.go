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
	caller, problem := auth.Check(exchange.request.Context(), server.settings, exchange.request.Header.Get("Authorization"), time.Now())
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	list := modelList{Object: "list", Data: []listedModel{}}
	for _, choice := range caller.Settings.ChoicesFor(caller.Key.Team) {
		list.Data = append(list.Data, listedModel{ID: choice.Name, Object: "model", OwnedBy: choice.Owner})
	}
	exchange.sendJSON(http.StatusOK, list)
}
