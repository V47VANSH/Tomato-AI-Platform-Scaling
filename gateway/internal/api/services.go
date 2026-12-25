package api

import (
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
)

// This file is for web services that are no models, such as a search or a map (docs/decisions/0049). The caller sends what the
// service wants, and we add the company's key.

var webService = dialect{
	read:      readCall,
	sendWhole: func(exchange *exchange, answer pipeline.Answer) { exchange.sendReply(answer) },
}

// callService serves /v1/services/{account}/{call}, and what may follow it.
func (server *Server) callService(exchange *exchange) {
	server.answerIn(webService, exchange)
}

func readCall(exchange *exchange, body []byte) (chat.Request, *chat.Error) {
	request := exchange.request
	rest, isGood := cleanPath(request.PathValue("rest"))
	if !isGood {
		return chat.Request{}, chat.InvalidRequest("", "The address has a part that goes back, or a sign that does not belong there.")
	}
	return chat.Request{
		Task: chat.Service, Model: request.PathValue("account") + "/" + request.PathValue("call"),
		Call: &chat.Call{
			Method: request.Method, Rest: rest, Query: request.URL.RawQuery,
			ContentType: request.Header.Get("Content-Type"), Accept: request.Header.Get("Accept"), Body: body,
		},
	}, nil
}

// cleanPath escapes a path anew, part by part. Nobody may leave the approved folder with "..", in whatever way it is
// written.
func cleanPath(path string) (clean string, isGood bool) {
	parts := strings.Split(path, "/")
	for position, part := range parts {
		if part == "." || part == ".." || strings.ContainsAny(part, "\\\x00") {
			return "", false
		}
		parts[position] = url.PathEscape(part)
	}
	return strings.Join(parts, "/"), true
}

// sendReply passes on what the service said, with its own status.
func (exchange *exchange) sendReply(answer pipeline.Answer) {
	reply := answer.Whole.Reply
	header := exchange.response.Header()
	header.Set("X-Content-Type-Options", "nosniff") // no browser may take it for a page of ours
	if len(reply.Body) > 0 {
		header.Set("Content-Length", strconv.Itoa(len(reply.Body)))
	}
	contentType := reply.ContentType
	if contentType == "" {
		contentType = "application/octet-stream"
	}
	exchange.begin(reply.Status, contentType)
	if len(reply.Body) > 0 { // a 204 may not have one
		exchange.write(reply.Body)
	}
}

type serviceList struct {
	Object string          `json:"object"`
	Data   []listedService `json:"data"`
}

type listedService struct {
	ID      string `json:"id"`
	Object  string `json:"object"`
	Address string `json:"address"` // of this gateway
	Method  string `json:"method"`
	Path    string `json:"path"` // of the service. Ends with "/" if more can follow
	OwnedBy string `json:"owned_by"`
}

// listServices serves GET /v1/services: the web services that this key may call.
func (server *Server) listServices(exchange *exchange) {
	caller, problem := auth.Check(exchange.request.Context(), server.settings, server.readProof(exchange), time.Now())
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	list := serviceList{Object: "list", Data: []listedService{}}
	for _, choice := range caller.Key.Choices(time.Now()) {
		approved, isCall := chat.ReadApprovedCall(choice.Call)
		if !isCall {
			continue // a model or a route
		}
		list.Data = append(list.Data, listedService{
			ID: choice.Name, Object: "service", Address: "/v1/services/" + choice.Name, Method: approved.Method, Path: approved.Path, OwnedBy: choice.Owner,
		})
	}
	exchange.sendJSON(http.StatusOK, list)
}
