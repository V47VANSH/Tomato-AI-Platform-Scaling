package startup

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/tools"
)

const (
	longestHeader  = 10 * time.Second  // to arrive
	idleConnection = 150 * time.Second // longer than the proxy keeps one (two minutes), so that it is never surprised

	// longestFinish is how long open answers may take when we stop. The longest are those of providers with Anthropic's
	// format: they may begin after 30 seconds and take 4 minutes. All others end within 90 seconds.
	longestFinish = 275 * time.Second
)

// Run serves requests until ctx ends. Then it lets the open answers finish and returns.
func Run(ctx context.Context, settings Settings, getenv func(string) string) error {
	shared, err := connectParts(ctx, settings, getenv)
	if err != nil {
		return err
	}
	defer shared.close()

	server := api.NewServer(shared.store, shared.requests, shared.traces, settings.Limits, settings.IsBehindProxy)
	defer server.StopShadows()
	if settings.HasTestHooks {
		server.AddTestHooks(api.TestHooks{Teams: shared.controlPlane, Route: settings.TestRoute})
	}
	return serve(ctx, settings, server)
}

// RunTools does the same for the gateway for tools. It has the same parts, because its calls go through the same steps, and a
// check of a policy can also ask a model.
func RunTools(ctx context.Context, settings Settings, getenv func(string) string) error {
	shared, err := connectParts(ctx, settings, getenv)
	if err != nil {
		return err
	}
	defer shared.close()
	return serve(ctx, settings, tools.NewServer(tools.Parts{
		Settings: shared.store, Pipeline: shared.requests, Traces: shared.traces, Credentials: shared.credentials, Token: settings.Token,
		Client: shared.careful, Keeper: shared.controlPlane,
		Knowledge:     &tools.Knowledge{Client: &http.Client{}, Address: settings.AgentRuntime, Token: settings.Token},
		Reports:       &tools.Reports{Client: &http.Client{}, Address: settings.ControlPlane, Token: settings.Token},
		IsBehindProxy: settings.IsBehindProxy, AllowsPlain: settings.AllowsPrivateURLs, Requests: settings.Limits.Requests, PerTeam: settings.Limits.RequestsPerTeam,
	}))
}

// door is what both kinds of gateway have.
type door interface {
	Handler() http.Handler
	StopAccepting()
}

func serve(ctx context.Context, settings Settings, server door) error {
	// Listening comes first and by itself, so that a port that is taken is reported at once.
	listener, err := net.Listen("tcp", settings.Address)
	if err != nil {
		return err
	}
	listening := &http.Server{
		Handler:           server.Handler(),
		ReadHeaderTimeout: longestHeader,
		IdleTimeout:       idleConnection,
		// No limit for a whole answer here: each step of a request has its own.
	}
	stopped := make(chan error, 1)
	go func() { stopped <- listening.Serve(listener) }()
	slog.Info("the gateway is running", "address", listener.Addr().String())

	select {
	case err := <-stopped: // it should never stop by itself
		return err
	case <-ctx.Done():
	}
	return stop(settings, server, listening)
}

// stop closes the gateway without losing a request: first it asks for no new ones, then it finishes the open ones.
func stop(settings Settings, server door, listening *http.Server) error {
	slog.Info("stopping: no new requests, please", "pause", settings.PauseBeforeStopping.String())
	server.StopAccepting()
	time.Sleep(settings.PauseBeforeStopping)

	// The time limit is new, because ctx has ended already.
	limit, cancel := context.WithTimeout(context.Background(), longestFinish)
	defer cancel()
	if err := listening.Shutdown(limit); err != nil {
		return errors.Join(errors.New("some answers were cut off"), err, listening.Close())
	}
	slog.Info("stopped: every open answer was finished")
	return nil
}
