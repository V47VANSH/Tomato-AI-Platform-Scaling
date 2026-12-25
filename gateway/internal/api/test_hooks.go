package api

import (
	"context"
	"net/http"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/overload"
)

// The evaluators' test hooks: two addresses that work without a key (docs/decisions/0028-test-hooks-v1.md).

const (
	largestWish = 1 << 20 // 1 MB, far more than 20 topics need

	// teamsAtOnce protects the control plane. Anybody can call this address.
	teamsAtOnce = 50
)

// TestTeams creates teams for evaluators. *config.ControlPlane does.
type TestTeams interface {
	CreateTestTeam(ctx context.Context, wish []byte, callerAddress string) (key string, problem *chat.Error)
}

// TestHooks is what the two addresses need.
type TestHooks struct {
	Teams TestTeams
	Route string // the shared route that test teams use. The chaos header is about its providers

}

// AddTestHooks switches the hooks on. Without it, their addresses do not exist.
func (server *Server) AddTestHooks(hooks TestHooks) {
	server.testHooks = &hooks
	server.teamPlaces = overload.NewLimit(teamsAtOnce)
}

// createTestTeam serves POST /api/eval/team.
func (server *Server) createTestTeam(exchange *exchange) {
	giveBack, isTaken := server.teamPlaces.Take(1)
	if !isTaken {
		exchange.refuse(chat.Unavailable("Too many test teams are being created. Please try again in a moment.", comeBackSoon))
		return
	}
	defer giveBack()

	wish, problem := readBody(exchange, largestWish)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	caller := auth.FindAddress(exchange.request, server.isBehindProxy).String()
	key, problem := server.testHooks.Teams.CreateTestTeam(exchange.request.Context(), wish, caller)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	// The key is only in the answer. Nothing between us and the caller may keep a copy.
	exchange.response.Header().Set("Cache-Control", "no-store")
	exchange.sendJSON(http.StatusOK, map[string]string{"api_key": key})
}

// listTestProviders serves GET /api/eval/providers: the names that the chaos header accepts.
func (server *Server) listTestProviders(exchange *exchange) {
	settings := server.settings.Current()
	if settings == nil {
		exchange.refuse(chat.Unavailable("The gateway is starting. Please try again in a moment.", comeBackSoon))
		return
	}
	exchange.sendJSON(http.StatusOK, map[string][]string{"providers": settings.ProvidersBehind(server.testHooks.Route)})
}
