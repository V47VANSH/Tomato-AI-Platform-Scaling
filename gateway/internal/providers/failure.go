package providers

import (
	"fmt"
	"time"
)

// FailureKind says what went wrong, as far as it matters for what to do next. internal/resilience decides that.
type FailureKind string

const (
	Unreachable    FailureKind = "unreachable"     // no connection
	TooSlow        FailureKind = "too_slow"        // connected, but no first word in time
	TimedOut       FailureKind = "timed_out"       // the whole answer took too long
	ServerError    FailureKind = "server_error"    // the provider says that it has a problem
	RateLimited    FailureKind = "rate_limited"    // we asked this provider too often
	OurMistake     FailureKind = "our_mistake"     // our key or our model name is wrong. The caller cannot help it
	CallersMistake FailureKind = "callers_mistake" // the provider refuses the content of the request
	BrokenAnswer   FailureKind = "broken_answer"   // the answer stopped in the middle or cannot be read
	CallerLeft     FailureKind = "caller_left"     // nobody waits for the answer any more. Not the provider's fault
	Chaos          FailureKind = "chaos"           // the caller's chaos header asked for a failure. Nobody was asked
)

// Failure is an attempt that did not work.
type Failure struct {
	Kind     FailureKind
	Provider string
	Status   int // of the provider's HTTP answer. 0 if there was none

	// Explanation is the provider's own message. Only for a CallersMistake may the caller see it: in other cases it can
	// describe our account.
	Explanation string

	// RetryAfter is how long the provider wants to be left alone. 0 if it did not say.
	RetryAfter time.Duration

	Cause error // what Go reported, if anything
}

// Error makes *Failure an error. It leaves out the explanation, because that can repeat a part of the request.
func (failure *Failure) Error() string {
	text := fmt.Sprintf("%s: %s", failure.Provider, failure.Kind)
	if failure.Status != 0 {
		text += fmt.Sprintf(" (status %d)", failure.Status)
	}
	if failure.Cause != nil {
		text += ": " + failure.Cause.Error()
	}
	return text
}

// Unwrap shows the cause to errors.Is and errors.AsType, which look through an error for one inside it.
func (failure *Failure) Unwrap() error {
	return failure.Cause
}
