package resilience

import (
	"sync"
	"time"
)

// Outcome is what a breaker learns from one attempt.
type Outcome int

// iota counts up from 0, so these are 0, 1 and 2. Unknown is 0, the value a variable has before anybody sets it.
const (
	Unknown Outcome = iota
	Worked
	Failed
)

// The rules of docs/architecture-v5.md, "Routing and resilience".
const (
	failuresInARowToOpen = 5
	callsToJudge         = 20 // the newest ones. Half of them failing is enough to open
	judgedPeriod         = 30 * time.Second
	firstWait            = 30 * time.Second
	longestWait          = 5 * time.Minute
	trialsToClose        = 3

	// restWithoutAdvice is for a provider that says "too many requests" but not when to come back.
	restWithoutAdvice = 10 * time.Second
)

type state int

const (
	closed   state = iota // normal: every request may pass
	open                  // broken: nobody may pass until the wait is over
	halfOpen              // on trial: a few may pass, to see whether it works again
)

// Breaker watches one model, like a fuse. When the model keeps failing it opens, so callers go to the next model at once
// and do not wait for one more failure.
//
// It never looks at the clock itself. The time is an argument, so tests can choose it.
type Breaker struct {
	lock sync.Mutex // many requests use one breaker at the same time

	state          state
	failuresInARow int
	recent         []call // the newest calls, at most callsToJudge
	wait           time.Duration
	openUntil      time.Time
	restUntil      time.Time

	trialsRunning int
	trialsWorked  int

	// round grows with every change of state. A visit that began in an earlier round says nothing about this one.
	round int
}

type call struct {
	endedAt time.Time
	failed  bool
}

// NewBreaker returns a closed breaker.
func NewBreaker() *Breaker {
	return &Breaker{wait: firstWait}
}

// Visit is the permission for one attempt. Whoever holds it must call Finish exactly once.
type Visit struct {
	breaker *Breaker
	round   int
}

// Enter asks whether the model may be tried now. It returns nil if not.
func (breaker *Breaker) Enter(now time.Time) *Visit {
	breaker.lock.Lock()
	defer breaker.lock.Unlock()

	if now.Before(breaker.restUntil) {
		return nil
	}
	if breaker.state == open {
		if now.Before(breaker.openUntil) {
			return nil
		}
		breaker.changeTo(halfOpen)
	}
	if breaker.state == halfOpen {
		if breaker.trialsRunning+breaker.trialsWorked >= trialsToClose {
			return nil // enough others are trying it for us
		}
		breaker.trialsRunning++
	}
	return &Visit{breaker: breaker, round: breaker.round}
}

// Finish reports how the attempt ended. It returns true if the breaker opened because of it.
func (visit *Visit) Finish(now time.Time, outcome Outcome) (opened bool) {
	breaker := visit.breaker
	breaker.lock.Lock()
	defer breaker.lock.Unlock()

	if visit.round != breaker.round {
		return false
	}
	if breaker.state == halfOpen {
		return breaker.finishTrial(now, outcome)
	}
	return breaker.finishCall(now, outcome)
}

// Rest keeps everybody away from a busy model for a while. advice is the provider's Retry-After, or 0. It is not followed
// for longer than our own longest wait: asking once in five minutes costs little, and the advice may be wrong.
func (breaker *Breaker) Rest(now time.Time, advice time.Duration) {
	if advice == 0 {
		advice = restWithoutAdvice
	}
	breaker.lock.Lock()
	defer breaker.lock.Unlock()
	breaker.restUntil = now.Add(min(advice, longestWait))
}

// OpenFor opens the breaker because somebody else found out that the model is broken. A breaker that is open for longer
// already stays as it is.
func (breaker *Breaker) OpenFor(now time.Time, wait time.Duration) {
	wait = min(wait, longestWait)
	breaker.lock.Lock()
	defer breaker.lock.Unlock()
	if breaker.state == open && !now.Add(wait).After(breaker.openUntil) {
		return
	}
	breaker.open(now, wait)
}

// AvailableAt returns when the model may be tried again. A moment that is not after now means: already.
func (breaker *Breaker) AvailableAt() time.Time {
	breaker.lock.Lock()
	defer breaker.lock.Unlock()
	if breaker.state == open && breaker.openUntil.After(breaker.restUntil) {
		return breaker.openUntil
	}
	return breaker.restUntil
}

// State says in one word whether the model may be asked, for the trace: closed, open or half_open.
func (breaker *Breaker) State(now time.Time) string {
	breaker.lock.Lock()
	defer breaker.lock.Unlock()
	switch {
	case now.Before(breaker.restUntil), breaker.state == open && now.Before(breaker.openUntil):
		return "open"
	case breaker.state == closed:
		return "closed"
	}
	return "half_open" // also when its wait is over and nobody has tried yet
}

// The methods below expect that the caller holds the lock.

func (breaker *Breaker) finishTrial(now time.Time, outcome Outcome) (opened bool) {
	breaker.trialsRunning--
	switch outcome {
	case Failed:
		breaker.open(now, min(2*breaker.wait, longestWait))
		return true
	case Worked:
		breaker.trialsWorked++
		if breaker.trialsWorked == trialsToClose {
			breaker.wait = firstWait
			breaker.changeTo(closed)
		}
	}
	return false
}

func (breaker *Breaker) finishCall(now time.Time, outcome Outcome) (opened bool) {
	if outcome == Unknown {
		return false
	}
	failed := outcome == Failed
	breaker.recent = append(breaker.recent, call{endedAt: now, failed: failed})
	if len(breaker.recent) > callsToJudge {
		breaker.recent = breaker.recent[1:] // forget the oldest
	}
	if !failed {
		breaker.failuresInARow = 0
		return false
	}
	breaker.failuresInARow++
	if breaker.failuresInARow >= failuresInARowToOpen || breaker.halfOfRecentFailed(now) {
		breaker.open(now, breaker.wait)
		return true
	}
	return false
}

func (breaker *Breaker) halfOfRecentFailed(now time.Time) bool {
	calls, failures := 0, 0
	for _, recent := range breaker.recent {
		if now.Sub(recent.endedAt) > judgedPeriod {
			continue
		}
		calls++
		if recent.failed {
			failures++
		}
	}
	return calls == callsToJudge && 2*failures >= calls
}

func (breaker *Breaker) open(now time.Time, wait time.Duration) {
	breaker.wait = wait
	breaker.openUntil = now.Add(wait)
	breaker.changeTo(open)
}

func (breaker *Breaker) changeTo(next state) {
	breaker.state = next
	breaker.round++
	breaker.failuresInARow = 0
	breaker.recent = nil
	breaker.trialsRunning = 0
	breaker.trialsWorked = 0
}
