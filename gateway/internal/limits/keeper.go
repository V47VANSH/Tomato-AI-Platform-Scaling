package limits

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"slices"
	"sync"
	"sync/atomic"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

const (
	// lookEvery is how often we look whether Redis is back, and send what it has missed.
	lookEvery = time.Second

	// mostAsks is how often one request asks a Redis that is late. One late answer says little: a gateway or a Redis whose
	// CPU is full for a moment is late too, and is not broken.
	mostAsks = 5

	// mostWaiting is how much usage may wait in memory for Redis. There is more only in the journal.
	mostWaiting = 20_000

	// handedInTogether is how many go to Redis at once. One after the other was slower than a busy gateway adds new ones,
	// so an outage only ended when the callers went away.
	handedInTogether = 50
)

// Keeper is what the rest of the gateway asks. It counts in Redis, together with all gateways. When Redis is away, or empty,
// it goes on alone within strict limits (docs/decisions/0019), and hands in what it has counted when Redis is back.
type Keeper struct {
	redis    *Limits
	gateways int
	answers  atomic.Int64 // from Redis, to all requests together. Atomic: many may add to it at once without a lock

	lock    sync.Mutex
	outage  *outage          // nil: Redis answers
	usedUp  map[string]empty // budgets that had nothing left when Redis last answered, by the counter's name
	waiting []settlement
}

// empty is a budget with nothing left.
type empty struct {
	refusal Refusal
	until   time.Time // when it begins anew. Zero: never
}

// settlement is usage that Redis has not taken yet.
type settlement struct {
	admission *Admission
	used      Amount
	record    []byte
}

// NewKeeper returns a keeper. gateways is how many copies of the gateway run: while Redis is down, each takes its share of
// a limit.
func NewKeeper(redis *Limits, gateways int) *Keeper {
	return &Keeper{redis: redis, gateways: gateways, usedUp: map[string]empty{}}
}

// Admit is the same as Limits.Admit, but it only fails if Redis has been away for too long, or a team has used its small
// allowance for that time.
func (keeper *Keeper) Admit(ctx context.Context, key *config.Key, request string, estimate Amount) (*Admission, *Refusal, error) {
	answersBefore := keeper.answers.Load()
	for ask := 1; ask <= mostAsks && !keeper.isAlone(); ask++ {
		admission, refusal, err := keeper.redis.Admit(ctx, key, request, estimate) // asking twice reserves once
		if err == nil {
			keeper.answers.Add(1)
			keeper.remember(key.Team, refusal)
			return admission, refusal, nil
		}
		if ctx.Err() != nil { // the caller left. That says nothing about Redis
			return nil, nil, err
		}
		nobodyHasAnAnswer := ask == mostAsks && keeper.answers.Load() == answersBefore
		if !isLate(err) || nobodyHasAnAnswer {
			keeper.beginOutage(err)
		}
	}
	return keeper.admitAlone(key, request, estimate)
}

// isLate tells a Redis that has not answered in time from one that cannot count.
func isLate(err error) bool {
	timeout, isFromNetwork := errors.AsType[net.Error](err) // our own time limit counts as one too
	return isFromNetwork && timeout.Timeout()
}

// Settle is the same as Limits.Settle. What Redis does not take now, it gets later. So nobody has to ask it again here.
func (keeper *Keeper) Settle(ctx context.Context, admission *Admission, used Amount, record []byte) error {
	done := settlement{admission: admission, used: used, record: record}
	if !keeper.isAlone() {
		err := keeper.redis.Settle(ctx, admission, used, record)
		if err == nil {
			return nil
		}
		if !isLate(err) {
			keeper.beginOutage(err)
		}
	}
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	if keeper.outage != nil {
		keeper.outage.settle(done)
	}
	if len(keeper.waiting) >= mostWaiting {
		return errors.New("too much usage waits for Redis already")
	}
	keeper.waiting = append(keeper.waiting, done)
	return nil
}

// Keep hands in what waits and looks for Redis after an outage, until ctx ends.
func (keeper *Keeper) Keep(ctx context.Context) {
	next := time.NewTicker(lookEvery)
	defer next.Stop()
	for {
		select {
		case <-next.C:
			if keeper.isAlone() || keeper.isAnyWaiting() {
				keeper.tryToReturn(ctx)
			}
		case <-ctx.Done():
			return
		}
	}
}

func (keeper *Keeper) isAlone() bool {
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	return keeper.outage != nil
}

func (keeper *Keeper) isAnyWaiting() bool {
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	return len(keeper.waiting) > 0
}

func (keeper *Keeper) beginOutage(err error) {
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	if keeper.outage == nil {
		keeper.outage = newOutage(keeper.redis.now())
		slog.Error("Redis cannot count. This gateway counts alone, within small limits", "error", err)
	}
}

// tryToReturn hands in what waits. The outage is over when Redis has everything.
func (keeper *Keeper) tryToReturn(ctx context.Context) {
	if keeper.redis.Check(ctx) != nil {
		return
	}
	for {
		next := keeper.takeWaiting()
		if len(next) == 0 {
			return // takeWaiting has ended the outage
		}
		failed := keeper.handIn(ctx, next)
		keeper.putBack(failed)
		if len(failed) == len(next) {
			return // Redis is away again
		}
	}
}

// takeWaiting takes the first ones out of the line. If there is none, the outage ends in the same moment, so that nothing
// can come in between and be left behind.
func (keeper *Keeper) takeWaiting() []settlement {
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	if len(keeper.waiting) > 0 {
		next := slices.Clone(keeper.waiting[:min(handedInTogether, len(keeper.waiting))])
		keeper.waiting = keeper.waiting[len(next):]
		return next
	}
	if keeper.outage != nil {
		slog.Info("Redis counts again, and has all usage", "outage", keeper.redis.now().Sub(keeper.outage.began).String())
	}
	keeper.outage, keeper.waiting = nil, nil
	return nil
}

// handIn returns those that Redis did not take. It may have taken one all the same, and only answered too late. Then it
// recognises it the next time, and counts it once.
func (keeper *Keeper) handIn(ctx context.Context, settlements []settlement) (failed []settlement) {
	var lock sync.Mutex
	var all sync.WaitGroup
	for _, done := range settlements {
		all.Go(func() {
			if keeper.redis.Settle(ctx, done.admission, done.used, done.record) != nil {
				lock.Lock()
				defer lock.Unlock()
				failed = append(failed, done)
			}
		})
	}
	all.Wait()
	return failed
}

func (keeper *Keeper) putBack(settlements []settlement) {
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	keeper.waiting = append(keeper.waiting, settlements...)
}

// remember takes note of budgets with nothing left. Such a team stays refused when Redis goes away.
func (keeper *Keeper) remember(team *config.Team, refusal *Refusal) {
	if refusal != nil && refusal.Reason == TooManyRequests {
		return // it says nothing about money
	}
	now := keeper.redis.now()
	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	if refusal == nil && len(keeper.usedUp) == 0 {
		return // nearly always
	}
	for _, counter := range countersOf(team, keeper.redis.testAllowance, now) {
		isThisOne := refusal != nil && counter.limit.Period == refusal.Period && counter.isShared == refusal.IsShared
		switch {
		case refusal == nil:
			delete(keeper.usedUp, counter.key)
		case isThisOne:
			keeper.usedUp[counter.key] = empty{refusal: *refusal, until: endOf(counter, now)}
		}
	}
	for name, budget := range keeper.usedUp {
		if budget.isOver(now) {
			delete(keeper.usedUp, name)
		}
	}
}

func endOf(counter counter, now time.Time) time.Time {
	if counter.resetsIn == 0 {
		return time.Time{}
	}
	return now.Add(counter.resetsIn)
}

func (budget empty) isOver(now time.Time) bool {
	return !budget.until.IsZero() && !now.Before(budget.until)
}
