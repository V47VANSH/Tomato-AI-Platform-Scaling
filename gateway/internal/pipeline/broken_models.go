package pipeline

import (
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/resilience"
)

// TellBroken tells the other gateways that nobody should ask a model for a while. It must not wait: a request is waiting
// for whoever calls it.
type TellBroken func(model string, wait time.Duration)

// TellOthers sets who is told when a model turns out to be broken. Call it before the first request.
func (pipeline *Pipeline) TellOthers(tell TellBroken) {
	pipeline.tellBroken = tell
}

// HearBroken is the other side: another gateway has found out that a model is broken. This is not told to anybody again,
// or two gateways would keep a model closed for ever by telling each other.
func (pipeline *Pipeline) HearBroken(model string, wait time.Duration) {
	now := time.Now()
	pipeline.breakers.Get(model, now).OpenFor(now, wait)
}

func (pipeline *Pipeline) tellOthers(model *config.Model, breaker *resilience.Breaker) {
	if pipeline.tellBroken != nil {
		pipeline.tellBroken(model.Name, time.Until(breaker.AvailableAt()))
	}
}
