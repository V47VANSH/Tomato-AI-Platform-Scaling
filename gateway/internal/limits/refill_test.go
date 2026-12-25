package limits

import (
	"context"
	"errors"
	"testing"
	"time"
)

// pretendLedger answers with a function of the test, and knows the use of some limits.
type pretendLedger struct {
	spent   func(ctx context.Context, day, month time.Time) ([]Spent, error)
	counted []Counted
}

func (ledger pretendLedger) ReadSpent(ctx context.Context, day, month time.Time) ([]Spent, error) {
	return ledger.spent(ctx, day, month)
}

func (ledger pretendLedger) ReadCounted(context.Context) ([]Counted, error) {
	return ledger.counted, nil
}

// ledgerOf checks for which day and month it is asked.
func ledgerOf(t *testing.T, teams ...Spent) pretendLedger {
	return pretendLedger{spent: func(_ context.Context, day, month time.Time) ([]Spent, error) {
		t.Helper()
		if !day.Equal(time.Date(2026, 12, 24, 0, 0, 0, 0, india)) || !month.Equal(time.Date(2026, 12, 1, 0, 0, 0, 0, india)) {
			t.Errorf("asked for %s and %s", day, month)
		}
		return teams, nil
	}}
}

func TestAnEmptyRedisCountsNothing(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	before := desk.mustAdmit(key, Amount{})
	desk.redis.FlushAll()
	if _, _, err := desk.Admit(t.Context(), Ask{Key: key, Request: "r"}); !errors.Is(err, errEmpty) {
		t.Errorf("admitted: %v", err)
	}
	if err := desk.Settle(t.Context(), before, Amount{MicroRupees: 5}, []byte("{}")); !errors.Is(err, errEmpty) {
		t.Errorf("settled: %v", err)
	}
	if err := desk.Check(t.Context()); !errors.Is(err, errEmpty) {
		t.Errorf("checked: %v", err)
	}
	if desk.redis.Exists(UsageRecords) || desk.redis.Exists("tomato:bud:{team}:total") {
		t.Error("something was counted")
	}
}

func TestTheLedgerFillsTheCounters(t *testing.T) {
	desk := newDesk(t)
	desk.redis.FlushAll()
	spent := Spent{Team: "team", Day: Amount{1, 10, 0}, Month: Amount{2, 20, 0}, Ever: Amount{3, 30, 0}}
	if err := Refill(t.Context(), desk.client, ledgerOf(t, spent, Spent{Team: "other"}), noon); err != nil {
		t.Fatal(err)
	}
	for name, expected := range map[string][2]string{"2026-12-24": {"1", "10"}, "2026-12": {"2", "20"}, "total": {"3", "30"}} {
		key := "tomato:bud:{team}:" + name
		if money, tokens := desk.redis.HGet(key, "spent"), desk.redis.HGet(key, "spent_tokens"); money != expected[0] || tokens != expected[1] {
			t.Errorf("%s: %s and %s", name, money, tokens)
		}
	}
	if day, ever := desk.redis.TTL("tomato:bud:{team}:2026-12-24"), desk.redis.TTL("tomato:bud:{team}:total"); day != 36*time.Hour || ever != 0 {
		t.Errorf("the day is kept for %s, everything for %s", day, ever)
	}
	if desk.redis.TTL(Ready) != 0 || desk.Check(t.Context()) != nil {
		t.Error("it is not ready")
	}
	desk.mustAdmit(keyOf(teamWith()), Amount{})
}

func TestCountersThatAreRightStayAsTheyAre(t *testing.T) {
	desk := newDesk(t)
	never := func(context.Context, time.Time, time.Time) ([]Spent, error) {
		t.Error("the ledger was asked")
		return nil, nil
	}
	if err := Refill(t.Context(), desk.client, pretendLedger{spent: never}, noon); err != nil {
		t.Fatal(err)
	}
}

// Two ingesters may begin at the same moment. When the second is done, teams have spent something already.
func TestTheSecondIngesterOverwritesNothing(t *testing.T) {
	desk := newDesk(t)
	desk.redis.FlushAll()
	slow := func(ctx context.Context, day, month time.Time) ([]Spent, error) {
		if err := Refill(ctx, desk.client, ledgerOf(t, Spent{Team: "team", Ever: Amount{7, 7, 0}}), noon); err != nil {
			t.Error(err)
		}
		return []Spent{{Team: "team", Ever: Amount{1, 1, 0}}}, nil
	}
	if err := Refill(t.Context(), desk.client, pretendLedger{spent: slow}, noon); err != nil {
		t.Fatal(err)
	}
	if spent := desk.redis.HGet("tomato:bud:{team}:total", "spent"); spent != "7" {
		t.Errorf("%s is spent", spent)
	}
}

func TestWithoutALedgerNothingIsFilled(t *testing.T) {
	desk := newDesk(t)
	desk.redis.FlushAll()
	broken := errors.New("the database is away")
	err := Refill(t.Context(), desk.client, pretendLedger{spent: func(context.Context, time.Time, time.Time) ([]Spent, error) { return nil, broken }}, noon)
	if !errors.Is(err, broken) || desk.redis.Exists(Ready) {
		t.Errorf("got %v", err)
	}
	desk.redis.SetError("LOADING")
	if err := Refill(t.Context(), desk.client, ledgerOf(t), noon); err == nil {
		t.Error("no error from a broken Redis")
	}
}
