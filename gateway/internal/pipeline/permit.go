package pipeline

import (
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/resilience"
)

// permit is the permission to ask a model once: the breaker lets us through, and the model has a place left. Whoever holds
// it must call finish exactly once, when the answer has ended and not when it begins.
type permit struct {
	breaker  *resilience.Breaker
	visit    *resilience.Visit
	giveBack func() // the place
	opened   func() // is called when this attempt opened the breaker
}

// enter returns nil if the model must not be asked now.
func (pipeline *Pipeline) enter(question Question, model *config.Model) *permit {
	giveBack, isTaken := pipeline.places.Take(model.Name)
	if !isTaken {
		return nil
	}
	breaker := pipeline.breakerFor(question, model)
	visit := breaker.Enter(time.Now())
	if visit == nil {
		giveBack()
		return nil
	}
	opened := func() { pipeline.tellOthers(model, breaker) }
	if question.wantsToFail(model) {
		opened = func() {} // a test by one key is nobody else's business
	}
	return &permit{breaker: breaker, visit: visit, giveBack: giveBack, opened: opened}
}

// breakerFor returns the breaker that decides. Failures by the chaos header count only for the key that sent it, so that
// a test cannot take a provider away from the other teams.
func (pipeline *Pipeline) breakerFor(question Question, model *config.Model) *resilience.Breaker {
	if question.wantsToFail(model) {
		return pipeline.chaosBreakers.Get(question.Caller.Key.CountsAs+" "+model.Name, time.Now())
	}
	return pipeline.breakers.Get(model.Name, time.Now())
}

// finish tells the breaker how it ended. failure is nil if the whole answer arrived.
func (permit *permit) finish(failure *providers.Failure) {
	permit.giveBack()
	if failure == nil {
		permit.visit.Finish(time.Now(), resilience.Worked)
		return
	}
	if permit.visit.Finish(time.Now(), resilience.ReactTo(failure.Kind, false).Outcome) {
		permit.opened()
	}
	if failure.Kind == providers.RateLimited {
		permit.breaker.Rest(time.Now(), failure.RetryAfter)
	}
}

// soonestRecovery returns when it is worth trying again: when the first of the models may be asked. At least a second, so
// that nobody tries again at once.
func (pipeline *Pipeline) soonestRecovery(question Question, models []*config.Model) time.Duration {
	var waits []time.Duration
	for _, model := range models {
		waits = append(waits, time.Until(pipeline.breakerFor(question, model).AvailableAt()))
	}
	return max(slices.Min(waits), time.Second)
}
