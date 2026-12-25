package startup

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"path/filepath"
	"time"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/sealed"
	"tomato-ai-platform/gateway/internal/shared"
	"tomato-ai-platform/gateway/internal/telemetry"
)

const (
	longestHeader  = 10 * time.Second // to arrive
	idleConnection = 2 * time.Minute  // longer than a load balancer keeps one, so that it is never the one who is surprised

	// longestFinish is how long open answers may take when we stop. The longest are those of providers with Anthropic's
	// format: they may begin after 30 seconds and take 4 minutes. All others end within 90 seconds.
	longestFinish = 275 * time.Second
)

// Run serves requests until ctx ends. Then it lets the open answers finish and returns.
func Run(ctx context.Context, settings Settings, getenv func(string) string) error {
	box, err := sealed.NewBox(settings.EncryptionKeys)
	if err != nil {
		return fmt.Errorf("TOMATO_ENCRYPTION_KEY: %w", err)
	}
	client, careful := providers.NewClient(), providers.NewClientForCustomModels(settings.AllowsPrivateURLs)
	connect := func(provider config.ProviderDocument, secrets config.Secrets) providers.Provider {
		chosen := client
		if provider.IsCustom {
			chosen = careful
		}
		account := providers.Account{Name: provider.Name, BaseURL: provider.BaseURL, Key: secrets.Key, Headers: secrets.Headers}
		switch provider.Format {
		case config.AnthropicFormat:
			return providers.NewAnthropicFormat(account, chosen, providers.AnthropicTimeLimits)
		case config.WebService:
			return providers.NewWebService(account, chosen)
		}
		return providers.NewOpenAIFormat(account, chosen, providers.DefaultTimeLimits)
	}
	prepare := func(document config.Document) (*config.Settings, error) {
		return config.Prepare(document, config.Credentials{Getenv: getenv, Box: box}, connect)
	}
	controlPlane := config.NewControlPlane(settings.ControlPlane, settings.Token, &http.Client{})
	store := config.NewStore(controlPlane, prepare)
	redis, err := shared.Connect(settings.Redis)
	if err != nil {
		// Without the error itself: it repeats the address, and that can hold a password.
		return fmt.Errorf("REDIS_LIMITS_URL is not an address such as %s", defaultRedis)
	}
	defer redis.Close()
	book, err := journal.Open(filepath.Join(settings.StateFolder, "journal"))
	if err != nil {
		return fmt.Errorf("TOMATO_STATE_DIR: %w", err)
	}
	defer book.Close()
	traceRedis, err := shared.Connect(settings.TraceRedis)
	if err != nil {
		return fmt.Errorf("REDIS_QUEUE_URL is not an address such as %s", defaultTraceRedis)
	}
	defer traceRedis.Close()
	traces := telemetry.Open(traceRedis.Client(), settings.TracesWaiting)
	defer traces.Close() // before its connection: what is deferred last runs first

	keeper := limits.NewKeeper(limits.New(redis.Client(), settings.TestAllowance), settings.Gateways)
	// Not with ctx: the open answers that finish after its end are counted too.
	untilStopped, stopKeeper := context.WithCancel(context.WithoutCancel(ctx))
	defer stopKeeper()
	go keeper.Keep(untilStopped)
	go book.HandOver(ctx, journal.NewLedgerClient(settings.Ingester, settings.JournalToken))

	requests := pipeline.New(pipeline.Parts{PlacesPerModel: settings.RequestsPerModel, Limiter: keeper, Book: book, Conversations: redis})
	connectOthers(ctx, settings, box, redis, store, requests)

	server := api.NewServer(store, requests, traces, settings.Limits)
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
