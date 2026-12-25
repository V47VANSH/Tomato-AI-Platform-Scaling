package anthropic

import (
	"cmp"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
)

// ErrorBody is how a refusal looks in this format.
type ErrorBody struct {
	Type      string       `json:"type"` // always "error"
	Error     ErrorDetails `json:"error"`
	RequestID string       `json:"request_id"`
}

// ErrorDetails is the inside of an ErrorBody.
type ErrorDetails struct {
	Type    string `json:"type"`
	Message string `json:"message"`
}

// WriteError says the same as our own error. If a provider has refused the request, its own words are kept: Claude Code
// recognises by them what it should leave out before it asks again.
func WriteError(problem *chat.Error, requestID string) ErrorBody {
	return ErrorBody{Type: "error", RequestID: requestID, Error: ErrorDetails{
		Type: errorType(problem.Status), Message: cmp.Or(problem.Quote, problem.Message),
	}}
}

// ErrorEvent is for an answer that has begun already.
func ErrorEvent(problem *chat.Error, requestID string) Event {
	return Event{errorEvent, write(WriteError(problem, requestID))}
}

func errorType(status int) string {
	switch status {
	case http.StatusUnauthorized:
		return "authentication_error"
	case http.StatusForbidden:
		return "permission_error"
	case http.StatusNotFound:
		return "not_found_error"
	case http.StatusTooManyRequests:
		return "rate_limit_error"
	}
	if status >= http.StatusInternalServerError {
		return "api_error"
	}
	return "invalid_request_error"
}

// StatusOf returns the HTTP status that belongs to an error in the middle of an answer. There it comes without one.
func (problem *ProviderError) StatusOf() int {
	switch problem.Type {
	case "invalid_request_error":
		return http.StatusBadRequest
	case "authentication_error":
		return http.StatusUnauthorized
	case "permission_error":
		return http.StatusForbidden
	case "not_found_error":
		return http.StatusNotFound
	case "request_too_large":
		return http.StatusRequestEntityTooLarge
	case "rate_limit_error":
		return http.StatusTooManyRequests
	}
	return http.StatusInternalServerError // overloaded_error, api_error, timeout_error
}
