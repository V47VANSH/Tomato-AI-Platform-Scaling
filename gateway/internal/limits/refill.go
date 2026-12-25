package limits

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/config"
)

// Ready is an entry in Redis which says that the counters are right. It is only missing if Redis is new, or has lost
// everything. Then nobody knows what the teams have spent, and both scripts refuse to count until the ingester has filled
// the counters from the ledger (docs/decisions/0039).
const Ready = "tomato:limits:ready"

var errEmpty = errors.New("the counters in Redis are missing. The ingester has not filled them yet")

// Spent is what a team has used until now, as the ledger says.
type Spent struct {
	Team             string
	Day, Month, Ever Amount
}

// Counted is one counter of a limit, as the ledger has it.
type Counted struct {
	Counter string     // as in records.CountedIn
	EndsAt  *time.Time // nil: never
	Used    Amount
}

// Ledger is what the counters can be filled from.
type Ledger interface {
	ReadSpent(ctx context.Context, beginOfDay, beginOfMonth time.Time) ([]Spent, error) // of all teams
	ReadCounted(ctx context.Context) ([]Counted, error)                                 // of all limits whose period is not over
}

// Refill writes the counters of all teams, if Redis has lost them. Call it only when no usage record waits in Redis:
// what is not in the ledger yet would be missing in the counters.
//
// The shared allowance of the test teams is not filled, because the ledger does not know which teams are for tests.
func Refill(ctx context.Context, client *redis.Client, ledger Ledger, now time.Time) error {
	// Watch makes the writing at the end fail if somebody else changes the entry meanwhile. Otherwise a second ingester
	// could overwrite what was spent since the first one was done.
	err := client.Watch(ctx, func(watched *redis.Tx) error {
		found, err := watched.Exists(ctx, Ready).Result()
		if err != nil || found == 1 {
			return err
		}
		now := now.In(india)
		year, month, day := now.Date()
		teams, err := ledger.ReadSpent(ctx, time.Date(year, month, day, 0, 0, 0, 0, india), time.Date(year, month, 1, 0, 0, 0, 0, india))
		if err != nil {
			return err
		}
		limits, err := ledger.ReadCounted(ctx)
		if err != nil {
			return err
		}
		_, err = watched.TxPipelined(ctx, func(all redis.Pipeliner) error {
			for _, spent := range teams {
				spent.write(ctx, all, now)
			}
			for _, counted := range limits {
				counted.write(ctx, all)
			}
			all.Set(ctx, Ready, "1", 0) // 0: it stays for ever
			return nil
		})
		return err
	}, Ready)
	if errors.Is(err, redis.TxFailedErr) {
		return nil // somebody else was quicker
	}
	if err != nil {
		return fmt.Errorf("the counters cannot be filled: %w", err)
	}
	return nil
}

func (spent Spent) write(ctx context.Context, all redis.Pipeliner, now time.Time) {
	for _, counter := range countersOf(Ask{Key: &config.Key{Team: &config.Team{ID: spent.Team}}}, 0, now) {
		used := spent.Ever
		switch counter.limit.Period {
		case config.PerDay:
			used = spent.Day
		case config.PerMonth:
			used = spent.Month
		}
		all.HSet(ctx, counter.key, "spent", used.MicroRupees, "spent_tokens", used.Tokens)
		if seconds := counter.forgetAfter(); seconds > 0 {
			all.Expire(ctx, counter.key, time.Duration(seconds)*time.Second)
		}
	}
}

func (counted Counted) write(ctx context.Context, all redis.Pipeliner) {
	key := limitCounters + counted.Counter
	all.HSet(ctx, key, "spent", counted.Used.MicroRupees, "spent_tokens", counted.Used.Tokens, "requests", counted.Used.Requests)
	if counted.EndsAt != nil {
		all.ExpireAt(ctx, key, counted.EndsAt.Add(time.Hour)) // a little longer, for requests that are not paid for yet
	}
}
