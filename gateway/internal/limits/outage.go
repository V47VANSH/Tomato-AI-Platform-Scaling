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
func (keeper *Keeper) admitAlone(ask Ask) (*Admission, *Refusal, error) {
	now := keeper.redis.now()
	admission := keeper.redis.newAdmission(ask, now)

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
		if !counter.refuses() {
			continue
		}
		if budget, isUsedUp := keeper.usedUp[counter.key]; isUsedUp && !budget.isOver(now) {
			refusal := budget.refusal
			refusal.RetryAfter = counter.window.resetsIn
			return nil, &refusal, nil
		}
		if refusal := counter.refuseNothing(); refusal != nil {
			return nil, refusal, nil
		}
		if counter.isAllowanceUsed(outage.used[counter.key], keeper.gateways) {
			return nil, nil, errNoneLeft
		}
	}

	if key := ask.Key; key.PerMinute != nil && !ask.IsPart {
		share := max(*key.PerMinute/keeper.gateways, 1)
		accepted := lastMinute(outage.accepted[key.CountsAs], now)
		if len(accepted) >= share {
			return nil, &Refusal{Reason: TooManyRequests, RetryAfter: accepted[len(accepted)-share].Add(minute).Sub(now)}, nil
		}
		outage.accepted[key.CountsAs] = append(accepted, now)
		left := share - len(accepted) - 1
		admission.PlacesLeft = &left
	}
	outage.add(admission, ask.Estimate)
	outage.reserved[ask.Request] = ask.Estimate
	return admission, nil, nil
}

// refuseNothing is for a budget of nothing. It is used up without asking anybody.
func (counter counter) refuseNothing() *Refusal {
	switch limit := counter.limit; {
	case isNothing(limit.MicroRupees):
		return counter.refusal(NoMoneyLeft)
	case isNothing(limit.Tokens):
		return counter.refusal(NoTokensLeft)
	case isNothing(limit.Requests):
		return counter.refusal(NoRequestsLeft)
	}
	return nil
}

func isNothing(limit *int64) bool { return limit != nil && *limit == 0 }

// isAllowanceUsed compares without dividing, so that a hundredth of a small budget is not rounded to nothing.
func (counter counter) isAllowanceUsed(used Amount, gateways int) bool {
	limit, part := counter.limit, int64(allowance)
	if limit.Period == config.PerMinute { // it begins anew in a moment. So each gateway takes its full share
		part = int64(gateways)
	}
	return isReached(limit.MicroRupees, used.MicroRupees*part) || isReached(limit.Tokens, used.Tokens*part) || isReached(limit.Requests, used.Requests*part)
}

func isReached(limit *int64, used int64) bool { return limit != nil && used >= *limit }

// lastMinute drops the requests that are 60 seconds old.
func lastMinute(accepted []time.Time, now time.Time) []time.Time {
	for len(accepted) > 0 && now.Sub(accepted[0]) >= minute {
		accepted = accepted[1:]
	}
	return accepted
}

func (outage *outage) add(admission *Admission, amount Amount) {
	for _, counter := range admission.counters {
		outage.used[counter.key] = outage.used[counter.key].plus(amount)
	}
}

// settle replaces the reservation by what was used. A request that Redis admitted has none here, and is only added.
func (outage *outage) settle(done settlement) {
	reserved := outage.reserved[done.admission.request]
	delete(outage.reserved, done.admission.request)
	outage.add(done.admission, done.used.plus(reserved.negative()))
}
