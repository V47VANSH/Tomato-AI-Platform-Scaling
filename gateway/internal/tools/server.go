// Package tools is the gateway for tools: one address for each server with tools, for programs that speak the Model Context
// Protocol (docs/decisions/0053). A caller proves who they are once, to us, and never sees the keys of the servers behind.
package tools

import (
	"encoding/json/v2"
	"log/slog"
	"math"
	"net/http"
	"strconv"
	"sync/atomic"
	"time"
	"uuid"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/overload"
	"tomato-ai-platform/gateway/internal/pipeline"
)

const largestCall = 4 << 20 // 4 MB

// Parts are what the server needs from outside.
type Parts struct {
	Settings      api.Settings
	Pipeline      *pipeline.Pipeline
	Traces        api.Traces
	Credentials   config.Credentials // opens the keys of servers that we only look at
	Token         string             // that the control plane proves itself with
	Client        *http.Client       // connects to tool servers
	Knowledge     *Knowledge         // searches in our documents
	Reports       *Reports           // answers questions about the platform
	Keeper        SignInKeeper       // knows how people have signed in there
	IsBehindProxy bool               // see auth.FindAddress
	AllowsPlain   bool               // people may sign in without https. Only for development
	Requests      int                // at once
	PerTeam       int                // of these, for one team
}

// Server answers calls from outside.
type Server struct {
	parts   Parts
	outside *Outside
	signIns *SignIns
	tokens  *tokens
	places  *overload.Limit
	shares  *overload.Shares

	isStopping atomic.Bool
}

// NewServer connects the parts.
func NewServer(parts Parts) *Server {
	signIns := &SignIns{client: parts.Client, box: parts.Credentials.Box, allowsPlain: parts.AllowsPlain}
	return &Server{
		parts: parts, outside: NewOutside(parts.Client), signIns: signIns,
		tokens: &tokens{keeper: parts.Keeper, signIns: signIns, known: map[whose]knownToken{}},
		places: overload.NewLimit(int64(parts.Requests)), shares: overload.NewShares(parts.PerTeam),
	}
}

// Handler lists every address and what answers it.
func (server *Server) Handler() http.Handler {
	addresses := http.NewServeMux()
	addresses.HandleFunc("/mcp/{server}", server.serveTools)
	addresses.HandleFunc("POST /internal/look", server.look)
	addresses.HandleFunc("POST /internal/sign-in/begin", server.beginSignIn)
	addresses.HandleFunc("POST /internal/sign-in/finish", server.finishSignIn)
	addresses.HandleFunc("POST /internal/sign-in/renew", server.renewSignIn)
	addresses.HandleFunc("GET /health", func(response http.ResponseWriter, _ *http.Request) {
		sendJSON(response, http.StatusOK, map[string]string{"status": "ok"})
	})
	addresses.HandleFunc("GET /ready", server.sayReady)
	addresses.HandleFunc("/", func(response http.ResponseWriter, _ *http.Request) { refuse(response, chat.NoSuchAddress()) })
	return addresses
}

// StopAccepting makes /ready say no.
func (server *Server) StopAccepting() {
	server.isStopping.Store(true)
}

func (server *Server) sayReady(response http.ResponseWriter, _ *http.Request) {
	if server.isStopping.Load() || server.parts.Settings.Current() == nil {
		sendJSON(response, http.StatusServiceUnavailable, map[string]string{"status": "not ready"})
		return
	}
	sendJSON(response, http.StatusOK, map[string]string{"status": "ready"})
}

// serveTools serves /mcp/{server}. The library speaks the protocol, in its newest form and in the older ones. We decide who is
// asking and which tools they see.
func (server *Server) serveTools(response http.ResponseWriter, request *http.Request) {
	id, begin := uuid.NewV7().String(), time.Now()
	response.Header().Set("X-Request-Id", id)
	giveBack, isTaken := server.places.Take(1)
	if !isTaken {
		refuse(response, chat.Unavailable("The gateway is full. Please try again in a moment.", time.Second))
		return
	}
	defer giveBack()
	visit, problem := server.enter(request)
	if problem != nil {
		slog.Info("a call for tools was refused", "request_id", id, "error", problem.Code)
		refuse(response, problem)
		return
	}
	giveBack, isTaken = server.shares.Take(visit.caller.Key.Team.ID)
	if !isTaken {
		refuse(response, chat.Unavailable("Your team has too many calls in progress. Please try again in a moment.", time.Second))
		return
	}
	defer giveBack()

	door := server.openDoor(visit)
	mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return door }, &mcp.StreamableHTTPOptions{
		Stateless:                    true, // any copy of us can answer any request
		JSONResponse:                 true,
		MaxRequestBodyBytes:          largestCall,
		PropagateRequestCancellation: true, // whoever hangs up does not want the call any more
		Logger:                       slog.New(slog.DiscardHandler),
	}).ServeHTTP(response, request)
	slog.Info("a call for tools was answered", "request_id", id, "server", visit.door.Name, "team_id", visit.caller.Key.Team.ID,
		"duration_ms", time.Since(begin).Milliseconds())
}

// visit is one call from outside.
type visit struct {
	caller    auth.Caller
	reportKey string // as it was sent, and only at our own server. Never log it
	door      *config.ToolDoor
	tools     []config.OfferedTool // that this caller may use now
	session   string
	labels    map[string]string
	dataLevel config.DataLevel
}

func (server *Server) enter(request *http.Request) (visit, *chat.Error) {
	now, proof := time.Now(), auth.ReadProof(request, server.parts.IsBehindProxy)
	isOurs, check := request.PathValue("server") == ourOwnServer, auth.CheckForTools
	if isOurs {
		check = auth.CheckForReports
	}
	caller, problem := check(request.Context(), server.parts.Settings, proof, now)
	if problem != nil {
		return visit{}, problem
	}
	about, problem := api.ReadAbout(request.Header, caller.Key)
	if problem != nil {
		return visit{}, problem
	}
	entered := visit{caller: caller, session: about.Session, labels: about.Labels, dataLevel: about.DataLevel}
	if isOurs {
		entered.reportKey, entered.door, entered.tools = auth.ReadBearer(proof.Authorization), ourDoor, ourDoor.Tools
		return entered, nil
	}
	door, tools, isKnown := caller.Settings.FindDoor(caller.Key, request.PathValue("server"), now)
	if !isKnown {
		return visit{}, chat.NoSuchAddress()
	}
	if len(tools) == 0 {
		return visit{}, chat.PermissionDenied("You may not use any of these tools. In the console you can see who gives access to them.")
	}
	entered.door, entered.tools = door, tools
	return entered, nil
}

func refuse(response http.ResponseWriter, problem *chat.Error) {
	if problem.RetryAfter > 0 {
		response.Header().Set("Retry-After", strconv.Itoa(int(math.Ceil(problem.RetryAfter.Seconds()))))
	}
	if problem.Status == http.StatusUnauthorized {
		response.Header().Set("WWW-Authenticate", "Bearer")
	}
	sendJSON(response, problem.Status, problem.Body())
}

func sendJSON(response http.ResponseWriter, status int, value any) {
	text, err := json.Marshal(value)
	if err != nil {
		slog.Error("an answer could not be turned into JSON", "error", err)
		status, text = http.StatusInternalServerError, []byte(`{}`)
	}
	response.Header().Set("Content-Type", "application/json")
	response.WriteHeader(status)
	_, _ = response.Write(text) // the caller may have left
}
