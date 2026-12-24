package api

import (
	"errors"
	"time"

	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

// Traces is where the record of a request goes. *telemetry.Queue is one.
type Traces interface {
	Add(trace records.Trace)
}

const (
	codeCallerLeft   = "caller_left"
	codeStreamBroken = "stream_broken"
)

// describe adds what only we know to the trace of the pipeline: the status and the times.
func (exchange *exchange) describe(answer pipeline.Answer) records.Trace {
	trace := answer.Trace()
	trace.StatusCode = exchange.status
	if exchange.failure != "" {
		trace.ErrorCode = &exchange.failure
	}
	if exchange.failure == codeCallerLeft {
		trace.StatusCode = pipeline.StatusCallerLeft // a stream has begun with 200, but nobody received its end
	}

	total := time.Since(exchange.arrivedAt)
	ours := exchange.ours
	if ours == 0 { // it was refused
		ours = total - answer.WaitedForProviders()
	}
	trace.TotalMs, trace.OverheadMs = milliseconds(total), milliseconds(ours)
	if answer.Stream != nil {
		firstWord := milliseconds(exchange.firstWord)
		trace.FirstTokenMs = &firstWord
	}
	return trace
}

// nameBreak says who ended a stream too early.
func nameBreak(err error) string {
	if failure, ok := errors.AsType[*providers.Failure](err); ok && failure.Kind == providers.CallerLeft {
		return codeCallerLeft
	}
	return codeStreamBroken
}
