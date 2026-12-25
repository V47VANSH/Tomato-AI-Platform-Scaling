package ingester

import (
	"context"
	"errors"
	"net"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/records"
)

// pretendLedger knows one team, or fails.
type pretendLedger struct{ problem error }

func (ledger pretendLedger) ReadSpent(context.Context, time.Time, time.Time) ([]limits.Spent, error) {
	return []limits.Spent{{Team: "team", Ever: limits.Amount{MicroRupees: 5}}}, ledger.problem
}

func (ledger pretendLedger) ReadCounted(context.Context) ([]limits.Counted, error) { return nil, nil }

func TestAnEmptyRedisIsFilledWhenAllUsageIsStored(t *testing.T) {
	log := readLog(t)
	client, server := newRedis(t)
	keeper := &Keeper{Redis: client, Ledger: pretendLedger{}}
	if err := client.XAdd(t.Context(), &redis.XAddArgs{Stream: records.UsageStream, ID: "1-1", Values: []any{"a", "b"}}).Err(); err != nil {
		t.Fatal(err)
	}
	if err := keeper.look(t.Context()); !errors.Is(err, errUsageWaits) || server.Exists(limits.Ready) {
		t.Fatalf("some usage waits: %v", err)
	}
	client.XDel(t.Context(), records.UsageStream, "1-1")
	if err := keeper.look(t.Context()); err != nil || server.HGet("tomato:bud:{team}:total", "spent") != "5" {
		t.Fatalf("got %v", err)
	}
	keeper.Ledger = nil // is not needed any more
	if err := keeper.look(t.Context()); err != nil {
		t.Error(err)
	}
	if strings.Count(log.String(), "are filled from the ledger") != 1 {
		t.Errorf("the log says %s", log)
	}
	server.FlushAll()
	away := errors.New("away")
	keeper.Ledger = pretendLedger{problem: away}
	if err := keeper.look(t.Context()); !errors.Is(err, away) || server.Exists(limits.Ready) {
		t.Errorf("without the ledger: %v", err)
	}
	// The database of the traces is away. The budgets do not need it.
	keeper.Ledger = pretendLedger{}
	keeper.Prepare = []func(context.Context) error{func(context.Context) error { return away }}
	keeper.preparedAt = time.Time{}
	if err := keeper.look(t.Context()); err == nil || !server.Exists(limits.Ready) {
		t.Errorf("the budgets are not filled: %v", err)
	}
	keeper.Prepare = nil
	server.SetError("LOADING")
	if keeper.look(t.Context()) == nil {
		t.Error("Redis is away, and nobody was told")
	}
}

func TestTablesArePreparedEveryHour(t *testing.T) {
	client, server := newRedis(t)
	_ = server.Set(limits.Ready, "1")
	var prepared int
	var fails error
	prepare := func(context.Context) error {
		prepared++
		return fails
	}
	keeper := &Keeper{Redis: client, Prepare: []func(context.Context) error{prepare, prepare}}
	expect := func(when string, expected int) {
		t.Helper()
		_ = keeper.look(t.Context())
		if prepared != expected {
			t.Errorf("%s: prepared %d times, expected %d", when, prepared, expected)
		}
	}
	expect("at the start", 2)
	expect("a moment later", 2)
	keeper.preparedAt = time.Now().Add(-prepareEvery)
	expect("an hour later", 4)
	keeper.preparedAt, fails = time.Time{}, errors.New("away")
	expect("both fail", 6)
	expect("so they are tried again", 8)
}

// In synctest the clock stands still, so this is one hour to the nanosecond on every system.
func TestTablesArePreparedAfterExactlyOneHour(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		prepared := 0
		prepare := func(context.Context) error {
			prepared++
			return nil
		}
		keeper := &Keeper{Prepare: []func(context.Context) error{prepare}, preparedAt: time.Now()}
		time.Sleep(prepareEvery - time.Nanosecond)
		if err := keeper.prepare(t.Context()); err != nil || prepared != 0 {
			t.Errorf("too early: prepared %d times, %v", prepared, err)
		}
		time.Sleep(time.Nanosecond)
		if err := keeper.prepare(t.Context()); err != nil || prepared != 1 {
			t.Errorf("an hour later: prepared %d times, %v", prepared, err)
		}
	})
}

func TestReadyFollowsTheTruth(t *testing.T) {
	log := readLog(t)
	synctest.Test(t, func(t *testing.T) {
		// Pretended time cannot wait for a network, so this Redis is one that nobody can reach.
		unreachable := func(context.Context, string, string) (net.Conn, error) { return nil, errors.New("away") }
		// The library would look up a name such as localhost in the real network, but not an address in numbers.
		client := redis.NewClient(&redis.Options{Addr: "127.0.0.1:1", Dialer: unreachable, MaxRetries: -1})
		defer client.Close()
		keeper := &Keeper{Redis: client}
		ctx, stop := context.WithCancel(t.Context())
		stopped := make(chan struct{})
		go func() {
			keeper.Keep(ctx)
			close(stopped)
		}()
		time.Sleep(5 * lookEvery)
		if keeper.IsReady() {
			t.Error("it is ready without Redis")
		}
		stop()
		<-stopped
	})
	if text := log.String(); len(text) == 0 || strings.Count(text, "not ready") != 1 {
		t.Errorf("the log says %s", text)
	}

	client, server := newRedis(t)
	_ = server.Set(limits.Ready, "1")
	keeper := &Keeper{Redis: client}
	ctx, stop := context.WithCancel(t.Context())
	defer stop()
	go keeper.Keep(ctx)
	eventually(t, "it is ready", keeper.IsReady)
}
