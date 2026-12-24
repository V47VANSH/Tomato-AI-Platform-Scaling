// Package resilience keeps answers coming while a provider fails. It decides what to do after a failure, and it stops
// asking a model that keeps failing.
package resilience

import (
	"time"

	"tomato-ai-platform/gateway/internal/providers"
)

// NextStep is what to do after an attempt that did not work.
type NextStep string

const (
	SameModelAgain NextStep = "same_model_again" // after a short wait
	NextModel      NextStep = "next_model"       // at once
	GiveUp         NextStep = "give_up"          // no other model could help
)

// Reaction is everything that follows from one kind of failure.
type Reaction struct {
	Next    NextStep
	Outcome Outcome // what the circuit breaker learns
}

// reactions is the table of docs/architecture-v3.md, "Routing and resilience", one line for each kind.
var reactions = map[providers.FailureKind]Reaction{
	providers.Unreachable:  {SameModelAgain, Failed},
	providers.ServerError:  {SameModelAgain, Failed},
	providers.BrokenAnswer: {SameModelAgain, Failed},

	// The caller has waited long enough. The same model would probably be slow again.
	providers.TooSlow:  {NextModel, Failed},
	providers.TimedOut: {NextModel, Failed},

	// Our key or model name stays wrong, however often we ask.
	providers.OurMistake: {NextModel, Failed},

	// The model is healthy, only busy. It rests, which is not a failure (see Visit.Rest).
	providers.RateLimited: {NextModel, Unknown},

	// The provider did its work: it read the request and found it wrong.
	providers.CallersMistake: {GiveUp, Worked},

	// A test of the way to the next model. It counts in a breaker of the caller's own (docs/decisions/0008).
	providers.Chaos: {NextModel, Failed},

	// We hung up, so we cannot know how it would have ended.
	providers.CallerLeft: {GiveUp, Unknown},
}

// ReactTo looks the failure up. A second attempt with the same model is allowed once.
func ReactTo(kind providers.FailureKind, isSecondAttempt bool) Reaction {
	reaction := reactions[kind]
	if reaction.Next == SameModelAgain && isSecondAttempt {
		reaction.Next = NextModel
	}
	return reaction
}

const (
	shortestPause = 100 * time.Millisecond
	longestPause  = 300 * time.Millisecond
)

// PauseBeforeRetry returns a time between the two limits. random is from 0 to 1. Without it, all requests that failed
// together would come back together and hit the provider at the same moment again.
func PauseBeforeRetry(random float64) time.Duration {
	return shortestPause + time.Duration(random*float64(longestPause-shortestPause))
}
