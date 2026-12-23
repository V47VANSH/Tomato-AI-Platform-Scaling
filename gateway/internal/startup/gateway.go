package startup

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
)

const (
	longestHeader  = 10 * time.Second // to arrive
	idleConnection = 2 * time.Minute  // longer than a load balancer keeps one, so that it is never the one who is surprised

	// longestFinish is how long open answers may take when we stop. No request lasts longer than 90 seconds.
	longestFinish = 95 * time.Second
)

// Run serves requests until ctx ends. Then it lets the open answers finish and returns.
func Run(ctx context.Context, settings Settings, getenv func(string) string) error {
	client := providers.NewClient()
	connect := func(name, baseURL, key string) providers.Provider {
		return providers.NewOpenAIFormat(name, baseURL, key, client, providers.DefaultTimeLimits)
	}
	prepare := func(document config.Document) (*config.Settings, error) {
		return config.Prepare(document, getenv, connect)
	}
	controlPlane := config.NewControlPlane(settings.ControlPlane, settings.Token, &http.Client{})
	store := config.NewStore(controlPlane, prepare)
	requests := pipeline.New(settings.RequestsPerModel)
	disconnect, err := connectOthers(ctx, settings, store, requests)
	if err != nil {
		return err
	}
	defer disconnect()

	server := api.NewServer(store, requests, settings.Limits)
	if settings.HasTestHooks {
		server.AddTestHooks(api.TestHooks{Teams: controlPlane, Route: settings.TestRoute, IsBehindProxy: settings.IsBehindProxy})
	}
	return serve(ctx, settings, server)
}

func serve(ctx context.Context, settings Settings, server *api.Server) error {
	// Listening comes first and by itself, so that a port that is taken is reported at once.
	listener, err := net.Listen("tcp", settings.Address)
	if err != nil {
		return err
	}
	door := &http.Server{
		Handler:           server.Handler(),
		ReadHeaderTimeout: longestHeader,
		IdleTimeout:       idleConnection,
		// No limit for a whole answer here: each step of a request has its own.
	}
	stopped := make(chan error, 1)
	go func() { stopped <- door.Serve(listener) }()
	slog.Info("the gateway is running", "address", listener.Addr().String())

	select {
	case err := <-stopped: // it should never stop by itself
		return err
	case <-ctx.Done():
	}
	return stop(settings, server, door)
}

// stop closes the gateway without losing a request: first it asks for no new ones, then it finishes the open ones.
func stop(settings Settings, server *api.Server, door *http.Server) error {
	slog.Info("stopping: no new requests, please", "pause", settings.PauseBeforeStopping.String())
	server.StopAccepting()
	time.Sleep(settings.PauseBeforeStopping)

	// The time limit is new, because ctx has ended already.
	limit, cancel := context.WithTimeout(context.Background(), longestFinish)
	defer cancel()
	if err := door.Shutdown(limit); err != nil {
		return errors.Join(errors.New("some answers were cut off"), err, door.Close())
	}
	slog.Info("stopped: every open answer was finished")
	return nil
}
