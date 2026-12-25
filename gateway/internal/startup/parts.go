package startup

import (
	"context"
	"fmt"
	"net/http"
	"path/filepath"
	"slices"

	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/sealed"
	"tomato-ai-platform/gateway/internal/shared"
	"tomato-ai-platform/gateway/internal/telemetry"
)

// parts are what the gateway for models and the one for tools have in common.
type parts struct {
	controlPlane *config.ControlPlane
	store        *config.Store
	requests     *pipeline.Pipeline
	traces       *telemetry.Queue
	credentials  config.Credentials
	careful      *http.Client // for addresses that people have typed in

	closing []func() // the last one first
}

func (parts *parts) close() {
	for _, end := range slices.Backward(parts.closing) {
		end()
	}
}

func (parts *parts) closeLater(end func()) {
	parts.closing = append(parts.closing, end)
}

func connectParts(ctx context.Context, settings Settings, getenv func(string) string) (found *parts, err error) {
	found = &parts{}
	defer func() {
		if err != nil {
			found.close()
		}
	}()
	box, err := sealed.NewBox(settings.EncryptionKeys)
	if err != nil {
		return found, fmt.Errorf("TOMATO_ENCRYPTION_KEY: %w", err)
	}
	found.credentials = config.Credentials{Getenv: getenv, Box: box}
	found.careful = providers.NewClientForCustomModels(settings.AllowsPrivateURLs)
	connect := connectTo(providers.NewClient(), found.careful)
	prepare := func(document config.Document) (*config.Settings, error) {
		return config.Prepare(document, found.credentials, connect)
	}
	found.controlPlane = config.NewControlPlane(settings.ControlPlane, settings.Token, &http.Client{})
	found.store = config.NewStore(found.controlPlane, prepare)
	redis, err := shared.Connect(settings.Redis)
	if err != nil {
		// Without the error itself: it repeats the address, and that can hold a password.
		return found, fmt.Errorf("REDIS_LIMITS_URL is not an address such as %s", defaultRedis)
	}
	found.closeLater(func() { _ = redis.Close() })
	book, err := journal.Open(filepath.Join(settings.StateFolder, "journal"))
	if err != nil {
		return found, fmt.Errorf("TOMATO_STATE_DIR: %w", err)
	}
	found.closeLater(book.Close)
	traceRedis, err := shared.Connect(settings.TraceRedis)
	if err != nil {
		return found, fmt.Errorf("REDIS_QUEUE_URL is not an address such as %s", defaultTraceRedis)
	}
	found.closeLater(func() { _ = traceRedis.Close() })
	found.traces = telemetry.Open(traceRedis.Client(), settings.TracesWaiting)
	found.closeLater(found.traces.Close) // before its connection

	keeper := limits.NewKeeper(limits.New(redis.Client(), settings.TestAllowance), settings.Gateways)
	// Not with ctx: the open answers that finish after its end are counted too.
	untilStopped, stopKeeper := context.WithCancel(context.WithoutCancel(ctx))
	found.closeLater(stopKeeper)
	go keeper.Keep(untilStopped)
	go book.HandOver(ctx, journal.NewLedgerClient(settings.Ingester, settings.JournalToken))

	answers, err := connectCache(ctx, settings, found)
	if err != nil {
		return found, err
	}
	found.requests = pipeline.New(pipeline.Parts{
		PlacesPerModel: settings.RequestsPerModel, Limiter: keeper, Book: book, Conversations: redis,
		Approvals: approvals{ControlPlane: found.controlPlane, Box: box}, Levels: redis, Cache: answers,
	})
	connectOthers(ctx, settings, box, redis, found.store, found.requests)
	return found, nil
}

// connectCache returns nil if there is none. A database that is down is no error: until it is back, every question is new.
func connectCache(ctx context.Context, settings Settings, found *parts) (pipeline.Cache, error) {
	if settings.CacheDatabase == "" {
		return nil, nil
	}
	// Not with ctx: answers that finish after its end are kept too.
	database, err := cache.ConnectDatabase(context.WithoutCancel(ctx), settings.CacheDatabase)
	if err != nil {
		return nil, fmt.Errorf("GATEWAY_CACHE_DATABASE_URL: %w", err)
	}
	found.closeLater(database.Close)
	connections := http.DefaultTransport.(*http.Transport).Clone()
	connections.MaxIdleConnsPerHost = 50 // the usual number is 2, and then nearly every question would open a new one
	models := &cache.Embedder{Address: settings.Embedder, Client: &http.Client{Transport: connections}}
	answers := cache.Open(database, models, settings.LongestCacheSearch)
	found.closeLater(answers.Close)
	return answers, nil
}

// approvals asks the control plane, and has our key for the fingerprints.
type approvals struct {
	*config.ControlPlane
	*sealed.Box
}

// connectTo makes the connections to providers. careful is for those whose address somebody has typed in.
func connectTo(usual, careful *http.Client) config.Connect {
	return func(provider config.ProviderDocument, secrets config.Secrets) providers.Provider {
		client := usual
		if provider.IsCustom {
			client = careful
		}
		account := providers.Account{Name: provider.Name, BaseURL: provider.BaseURL, Key: secrets.Key, Headers: secrets.Headers}
		switch provider.Format {
		case config.AnthropicFormat:
			return providers.NewAnthropicFormat(account, client, providers.AnthropicTimeLimits)
		case config.WebService:
			return providers.NewWebService(account, client)
		}
		return providers.NewOpenAIFormat(account, client, providers.DefaultTimeLimits)
	}
}
