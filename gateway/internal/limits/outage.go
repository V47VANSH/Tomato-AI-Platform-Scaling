package limits

import (
	"errors"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

const (
	// longestOutage is how long a gateway goes on without Redis. After that nobody can say what the teams have spent.
	longestOutage = 15 * time.Minute

	// allowance is what a team may spend at each gateway during an outage: a hundredth of its budget.
	allowance = 100

	minute = time.Minute
)

var (
	errTooLong  = errors.New("too long without Redis")
	errNoneLeft = errors.New("the team has used its allowance for the time without Redis")
)

// outage is what one gateway counts by itself while Redis is away.
type outage struct {
	began    time.Time
	accepted map[string][]time.Time // the requests of the last minute, by Key.CountsAs
	used     map[string]Amount      // spent and reserved together, by the counter's name
	reserved map[string]Amount      // by request
}

func newOutage(now time.Time) *outage {
	return &outage{began: now, accepted: map[string][]time.Time{}, used: map[string]Amount{}, reserved: map[string]Amount{}}
}

// admitAlone decides like admit.lua, with what this gateway knows.
func (keeper *Keeper) admitAlone(key *config.Key, request string, estimate Amount) (*Admission, *Refusal, error) {
	now := keeper.redis.now()
	admission := keeper.redis.newAdmission(key, request, now)

	keeper.lock.Lock()
	defer keeper.lock.Unlock()
	outage := keeper.outage
	if outage == nil { // Redis came back a moment ago
		outage = newOutage(now)
	}
	if now.Sub(outage.began) >= longestOutage {
		return nil, nil, errTooLong
	}
	for _, counter := range admission.counters {
		if budget, isUsedUp := keeper.usedUp[counter.key]; isUsedUp && !budget.isOver(now) {
			refusal := budget.refusal
			refusal.RetryAfter = counter.resetsIn
			return nil, &refusal, nil
		}
		if refusal := counter.refuseNothing(); refusal != nil {
			return nil, refusal, nil
		}
		if counter.isAllowanceUsed(outage.used[counter.key]) {
			return nil, nil, errNoneLeft
		}
	}

	if key.PerMinute != nil {
		share := max(*key.PerMinute/keeper.gateways, 1)
		accepted := lastMinute(outage.accepted[key.CountsAs], now)
		if len(accepted) >= share {
			return nil, &Refusal{Reason: TooManyRequests, RetryAfter: accepted[len(accepted)-share].Add(minute).Sub(now)}, nil
		}
		outage.accepted[key.CountsAs] = append(accepted, now)
		left := share - len(accepted) - 1
		admission.PlacesLeft = &left
	}
	outage.add(admission, estimate)
	outage.reserved[request] = estimate
	return admission, nil, nil
}

// refuseNothing is for a budget of nothing. It is used up without asking anybody.
func (counter counter) refuseNothing() *Refusal {
	refusal := &Refusal{Period: counter.limit.Period, IsShared: counter.isShared, RetryAfter: counter.resetsIn}
	switch limit := counter.limit; {
	case limit.MicroRupees != nil && *limit.MicroRupees == 0:
		refusal.Reason = NoMoneyLeft
	case limit.Tokens != nil && *limit.Tokens == 0:
		refusal.Reason = NoTokensLeft
	default:
		return nil
	}
	return refusal
}

// isAllowanceUsed compares without dividing, so that a hundredth of a small budget is not rounded to nothing.
func (counter counter) isAllowanceUsed(used Amount) bool {
	limit := counter.limit
	return limit.MicroRupees != nil && used.MicroRupees*allowance >= *limit.MicroRupees ||
		limit.Tokens != nil && used.Tokens*allowance >= *limit.Tokens
}

// lastMinute drops the requests that are 60 seconds old.
func lastMinute(accepted []time.Time, now time.Time) []time.Time {
	for len(accepted) > 0 && now.Sub(accepted[0]) >= minute {
		accepted = accepted[1:]
	}
	return accepted
}

func (outage *outage) add(admission *Admission, amount Amount) {
	for _, counter := range admission.counters {
		used := outage.used[counter.key]
		outage.used[counter.key] = Amount{MicroRupees: used.MicroRupees + amount.MicroRupees, Tokens: used.Tokens + amount.Tokens}
	}
}

// settle replaces the reservation by what was used. A request that Redis admitted has none here, and is only added.
func (outage *outage) settle(done settlement) {
	reserved := outage.reserved[done.admission.request]
	delete(outage.reserved, done.admission.request)
	outage.add(done.admission, Amount{MicroRupees: done.used.MicroRupees - reserved.MicroRupees, Tokens: done.used.Tokens - reserved.Tokens})
}
