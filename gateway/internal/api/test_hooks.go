package api

import (
	"context"
	"net"
	"net/http"
	"strings"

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

	// IsBehindProxy says that every call comes through our own proxy, which writes the caller's address into a header.
	// Without a proxy, a caller could write there whatever they like.
	IsBehindProxy bool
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
	caller := findCallerAddress(exchange.request, server.testHooks.IsBehindProxy)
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

// findCallerAddress returns the address that a call came from.
func findCallerAddress(request *http.Request, isBehindProxy bool) string {
	if isBehindProxy {
		// "X-Forwarded-For: 1.2.3.4, 203.0.113.7". Every proxy adds the address it saw at the end, so only the last one
		// is from our own proxy. The caller may have invented those before it.
		all := strings.Join(request.Header.Values("X-Forwarded-For"), ",")
		last := strings.TrimSpace(all[strings.LastIndex(all, ",")+1:])
		if net.ParseIP(last) != nil {
			return last
		}
	}
	host, _, _ := net.SplitHostPort(request.RemoteAddr) // Go itself wrote it, so it has the right form
	return host
}
