// Package ingester moves what the gateways leave behind from Redis into the databases: usage into the ledger, traces into
// their own database. No request waits for it. While it is away, the records wait in Redis.
package ingester

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"sync"
	"time"
	"uuid"

	"tomato-ai-platform/gateway/internal/records"
	"tomato-ai-platform/gateway/internal/shared"
)

const (
	tracesAtOnce = 100 // they have up to 35 KB each

	longestRequest = 40 * time.Second
	longestFinish  = 10 * time.Second
)

var errUsageWaits = errors.New("the counters in Redis are missing, and some usage is not in the ledger yet")

// Run works until ctx ends.
func Run(ctx context.Context, settings Settings) error {
	redis, err := shared.Connect(settings.Redis)
	if err != nil {
		return errors.New("REDIS_LIMITS_URL is not an address of Redis") // err could repeat a password
	}
	defer redis.Close()
	traceRedis, err := shared.Connect(settings.TraceRedis)
	if err != nil {
		return errors.New("REDIS_QUEUE_URL is not an address of Redis")
	}
	defer traceRedis.Close()
	ledger, err := ConnectDatabase(ctx, settings.Database)
	if err != nil {
		return fmt.Errorf("INGESTER_DATABASE_URL: %w", err)
	}
	defer ledger.Close()
	telemetry, err := ConnectDatabase(ctx, settings.TelemetryDatabase)
	if err != nil {
		return fmt.Errorf("INGESTER_TELEMETRY_DATABASE_URL: %w", err)
	}
	defer telemetry.Close()

	us := uuid.NewV7().String()
	usage := &Mover{Redis: redis.Client(), Stream: records.UsageStream, AtOnce: records.MostAtOnce, Us: us, Save: ledger.AddUsage}
	traces := &Mover{Redis: traceRedis.Client(), Stream: records.TraceStream, AtOnce: tracesAtOnce, Us: us, Save: telemetry.AddTraces}
	forwarder, err := NewForwarder(settings.OtherSystem, settings.OtherHeaders)
	if err != nil {
		return err
	}
	if forwarder != nil {
		traces.Save = forwarder.After(telemetry.AddTraces)
	}
	keeper := &Keeper{Redis: redis.Client(), Ledger: ledger, Prepare: []func(context.Context) error{ledger.PrepareMonths, telemetry.PrepareDays}}

	var all sync.WaitGroup
	defer all.Wait() // before the connections close: what is deferred last runs first
	ctx, stop := context.WithCancel(ctx)
	defer stop()
	all.Go(func() { usage.Move(ctx) })
	all.Go(func() { traces.Move(ctx) })
	all.Go(func() { keeper.Keep(ctx) })
	if forwarder != nil {
		all.Go(func() { forwarder.Run(ctx) })
	}
	return serve(ctx, settings.Address, &Door{Token: settings.Token, IsReady: keeper.IsReady, Redis: redis.Client(), Save: ledger.AddUsage})
}

func serve(ctx context.Context, address string, door *Door) error {
	listener, err := net.Listen("tcp", address)
	if err != nil {
		return err
	}
	server := &http.Server{Handler: door.Handler(), ReadTimeout: longestRequest, WriteTimeout: longestRequest}
	stopped := make(chan error, 1)
	go func() { stopped <- server.Serve(listener) }()
	slog.Info("the ingester is running", "address", listener.Addr().String())
	select {
	case err := <-stopped: // it should never stop by itself
		return err
	case <-ctx.Done():
	}
	slog.Info("stopping. What is not stored yet stays in Redis")
	limit, cancel := context.WithTimeout(context.Background(), longestFinish)
	defer cancel()
	return server.Shutdown(limit)
}
