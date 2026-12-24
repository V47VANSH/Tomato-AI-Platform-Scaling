package ingester

import (
	"context"
	"errors"
	"log/slog"
	"sync/atomic"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/records"
)

const (
	prepareEvery = time.Hour
	lookEvery    = time.Second
)

// Keeper does what must be done now and then: it prepares the tables for the next days, and fills the counters of the
// budgets if Redis has lost them.
type Keeper struct {
	Redis   *redis.Client
	Prepare []func(context.Context) error
	Spent   limits.ReadSpent

	isReady    atomic.Bool
	preparedAt time.Time // zero: not yet
	isFailing  bool
}

// IsReady says whether the tables are prepared and the counters are right.
func (keeper *Keeper) IsReady() bool { return keeper.isReady.Load() }

// Keep works until ctx ends.
func (keeper *Keeper) Keep(ctx context.Context) {
	for ctx.Err() == nil {
		err := keeper.look(ctx)
		keeper.isReady.Store(err == nil)
		if err != nil && !keeper.isFailing && ctx.Err() == nil {
			slog.Error("not ready", "error", err)
		}
		keeper.isFailing = err != nil
		pause(ctx, lookEvery)
	}
}

// look does each thing whether or not another one fails: the budgets do not need the database of the traces. They come
// first, because gateways wait for them.
func (keeper *Keeper) look(ctx context.Context) error {
	return errors.Join(keeper.refill(ctx), keeper.prepare(ctx))
}

func (keeper *Keeper) prepare(ctx context.Context) error {
	if !keeper.preparedAt.IsZero() && time.Since(keeper.preparedAt) < prepareEvery {
		return nil
	}
	var problems []error
	for _, prepare := range keeper.Prepare {
		problems = append(problems, prepare(ctx))
	}
	if err := errors.Join(problems...); err != nil { // Join leaves out every nil
		return err
	}
	keeper.preparedAt = time.Now()
	return nil
}

func (keeper *Keeper) refill(ctx context.Context) error {
	found, err := keeper.Redis.Exists(ctx, limits.Ready).Result()
	if err != nil || found == 1 {
		return err
	}
	// What still waits is not in the ledger yet, and would be missing. No new record can come now: without the sign,
	// settle.lua refuses.
	waiting, err := keeper.Redis.XLen(ctx, records.UsageStream).Result()
	if err != nil {
		return err
	}
	if waiting > 0 {
		return errUsageWaits
	}
	if err := limits.Refill(ctx, keeper.Redis, keeper.Spent, time.Now()); err != nil {
		return err
	}
	slog.Info("Redis was empty. The counters of the budgets are filled from the ledger")
	return nil
}
