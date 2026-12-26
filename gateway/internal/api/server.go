// Package api is the gateway's face to the outside: addresses, headers, bytes. The work itself is in internal/pipeline.
package api

import (
	"log/slog"
	"net/http"
	"sync/atomic"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/overload"
	"tomato-ai-platform/gateway/internal/pipeline"
)

// Settings is where the newest settings are. *config.Store is one.
type Settings interface {
	auth.Known
	Current() *config.Settings
}

// Limits say how much work one gateway accepts.
type Limits struct {
	Requests        int   // answers in progress
	RequestsPerTeam int   // of these, for one team
	BodyBytes       int64 // of all request bodies together, held in memory
}

// Server answers calls from outside.
type Server struct {
	settings Settings
	pipeline *pipeline.Pipeline
	traces   Traces

	places *overload.Limit
	spare  *overload.Limit // the places that evaluations may take
	shares *overload.Shares
	bodies *overload.Limit

	isBehindProxy bool // see auth.FindAddress

	testHooks  *TestHooks // nil: switched off
	teamPlaces *overload.Limit

	shadows *shadows

	isStopping atomic.Bool
}

// partForEvaluations: of all places, evaluations may take one in four. Live requests always find the others.
const partForEvaluations = 4

// NewServer connects the parts.
func NewServer(settings Settings, pipeline *pipeline.Pipeline, traces Traces, limits Limits, isBehindProxy bool) *Server {
	return &Server{
		settings: settings,
		pipeline: pipeline,
		traces:   traces,
		places:   overload.NewLimit(int64(limits.Requests)),
		spare:    overload.NewLimit(max(1, int64(limits.Requests/partForEvaluations))),
		shares:   overload.NewShares(limits.RequestsPerTeam),
		bodies:   overload.NewLimit(limits.BodyBytes),

		isBehindProxy: isBehindProxy,
		shadows:       newShadows(),
	}
}

func (server *Server) readProof(exchange *exchange) auth.Proof {
	return auth.Proof{Authorization: exchange.credential(), From: auth.FindAddress(exchange.request, server.isBehindProxy)}
}

// Handler lists every address and what answers it.
func (server *Server) Handler() http.Handler {
	addresses := http.NewServeMux()
	handle := func(pattern string, answer func(*exchange)) {
		addresses.HandleFunc(pattern, func(response http.ResponseWriter, request *http.Request) {
			follow(pattern, response, request, answer)
		})
	}
	handle("POST /v1/chat/completions", server.answerChat)
	handle("POST /v1/responses", server.answerResponses)
	handle("POST /v1/messages", server.answerMessages)
	handle("POST /v1/embeddings", server.answerTask(chat.Embedding))
	handle("POST /v1/rerank", server.answerTask(chat.Rerank))
	handle("POST /v1/moderations", server.answerTask(chat.Moderation))
	handle("POST /v1/messages/count_tokens", server.countTokens)
	handle("POST /v1/explain", server.explain)
	handle("POST /v1/guardrails/try", server.tryChecks)
	handle("GET /v1/models", server.listModels)
	handle("GET /v1/services", server.listServices)
	handle("/v1/services/{account}/{call}", server.callService) // whichever method: the approved call decides
	handle("/v1/services/{account}/{call}/{rest...}", server.callService)
	handle("GET /health", server.sayHealthy)
	handle("GET /ready", server.sayReady)
	if server.testHooks != nil {
		handle("POST /api/eval/team", server.createTestTeam)
		handle("GET /api/eval/providers", server.listTestProviders)
	}
	handle("/", refuseUnknownAddress) // everything else
	return addresses
}

// StopAccepting makes /ready say no, so that the load balancer sends new requests elsewhere. Requests that still come are
// answered.
func (server *Server) StopAccepting() {
	server.isStopping.Store(true)
}

// follow runs around every call and writes its log line.
func follow(pattern string, response http.ResponseWriter, request *http.Request, answer func(*exchange)) {
	exchange := newExchange(response, request)
	defer func() {
		if crash := recover(); crash != nil {
			// A mistake in our code. This request is lost, but the others must not notice.
			slog.Error("a request crashed", "request_id", exchange.id, "address", pattern, "crash", crash)
			if exchange.status == 0 {
				exchange.refuse(chat.Unavailable("Something went wrong on our side.", time.Second))
			}
		}
		exchange.log(pattern)
	}()
	answer(exchange)
}

// log writes one line for each call. The pattern stands for the address, because a real one can hold anything that a
// caller typed.
func (exchange *exchange) log(pattern string) {
	level := slog.LevelInfo
	if pattern == "GET /health" || pattern == "GET /ready" {
		level = slog.LevelDebug // asked every few seconds
	}
	fields := []any{
		"request_id", exchange.id, "address", pattern, "status", exchange.status,
		"duration_ms", time.Since(exchange.arrivedAt).Milliseconds(),
	}
	slog.Log(exchange.request.Context(), level, "a request was answered", append(fields, exchange.notes...)...)
}

func refuseUnknownAddress(exchange *exchange) {
	exchange.refuse(chat.NoSuchAddress())
}

// sayHealthy: the process runs. A restart would not help with anything else.
func (server *Server) sayHealthy(exchange *exchange) {
	exchange.sendJSON(http.StatusOK, map[string]string{"status": "ok"})
}

// sayReady: this gateway can serve requests, and wants new ones.
func (server *Server) sayReady(exchange *exchange) {
	switch {
	case server.isStopping.Load():
		exchange.sendJSON(http.StatusServiceUnavailable, map[string]string{"status": "stopping"})
	case server.settings.Current() == nil:
		exchange.sendJSON(http.StatusServiceUnavailable, map[string]string{"status": "no settings yet"})
	default:
		exchange.sendJSON(http.StatusOK, map[string]string{"status": "ready"})
	}
}
