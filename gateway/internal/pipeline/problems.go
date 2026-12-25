package pipeline

import (
	"errors"
	"fmt"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// StatusCallerLeft is not a real HTTP status. Many servers write it into their log when the caller hung up. Nobody
// receives it.
const StatusCallerLeft = 499

var callerLeft = &chat.Error{Status: StatusCallerLeft, Code: "caller_left", Message: "The caller hung up."}

// asFailure expects what the interface providers.Provider promises. Anything else would be a mistake in our own code.
func asFailure(err error) *providers.Failure {
	if failure, ok := errors.AsType[*providers.Failure](err); ok {
		return failure
	}
	return &providers.Failure{Kind: providers.BrokenAnswer, Cause: err}
}

// explain tells the caller why no other model was asked.
func explain(failure *providers.Failure) *chat.Error {
	if failure.Kind == providers.CallerLeft {
		return callerLeft
	}
	message := fmt.Sprintf("The provider %s refused the request.", failure.Provider)
	if failure.Explanation != "" {
		message = fmt.Sprintf("The provider %s refused the request: %s", failure.Provider, failure.Explanation)
	}
	problem := chat.InvalidRequest("", message)
	problem.Quote = failure.Explanation
	return problem
}
