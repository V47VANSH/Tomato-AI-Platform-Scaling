package chat

import (
	"fmt"
	"net/http"
	"time"
)

// Error is a refusal in OpenAI's format, so that the official SDKs raise the right exception.
type Error struct {
	Status     int           // of the HTTP answer
	Code       string        // for programs. One of the constants below
	Message    string        // for people
	Param      string        // the field that is wrong, if it is one field
	RetryAfter time.Duration // when to try again. 0 means that we cannot say

	// Quote is the provider's own message, if it refused the request. Claude Code looks for certain words in it.
	Quote string

	// WaitingCall is the id of a call of a tool that a person must allow first.
	WaitingCall string
}

// The codes a caller can get. They are fixed in contracts/gateway.openapi.yaml.
const (
	CodeInvalidRequest     = "invalid_request"
	CodeBlockedTopic       = "blocked_topic"
	CodeGuardrailRefused   = "guardrail_refused"
	CodeInvalidKey         = "invalid_api_key"
	CodePermissionDenied   = "permission_denied"
	CodeWrongFormat        = "schema_validation_failed"
	CodeRateLimitExceeded  = "rate_limit_exceeded"
	CodeBudgetExceeded     = "budget_exceeded"
	CodeAllProvidersFailed = "all_providers_failed"
	CodeServiceUnavailable = "service_unavailable"
)

// Error makes *Error fit Go's own interface "error", like inheriting from Exception in Python. Any type with this
// method fits; nothing has to be declared.
func (problem *Error) Error() string {
	return problem.Code + ": " + problem.Message
}

// InvalidRequest is a mistake of the caller. field may be empty.
func InvalidRequest(field, message string) *Error {
	return &Error{Status: http.StatusBadRequest, Code: CodeInvalidRequest, Param: field, Message: message}
}

// InvalidKey is a key that we checked and do not know.
func InvalidKey() *Error {
	return &Error{Status: http.StatusUnauthorized, Code: CodeInvalidKey,
		Message: `The API key is missing, wrong, expired or revoked. Send it as "Authorization: Bearer <key>".`}
}

// InvalidPass is the same for a pass from the console, which nobody has typed in.
func InvalidPass() *Error {
	return &Error{Status: http.StatusUnauthorized, Code: CodeInvalidKey,
		Message: "This pass from the console is wrong or has ended. The console gives you a new one."}
}

// PermissionDenied is a good key that may not do this.
func PermissionDenied(message string) *Error {
	return &Error{Status: http.StatusForbidden, Code: CodePermissionDenied, Message: message}
}

// NoSuchAddress is for an address that does not exist, and for one that is switched off: nobody can tell them apart.
func NoSuchAddress() *Error {
	return &Error{Status: http.StatusNotFound, Code: CodeInvalidRequest, Message: "There is nothing at this address."}
}

// BlockedTopic is for a team that does not want this subject.
func BlockedTopic(topic string) *Error {
	return &Error{Status: http.StatusBadRequest, Code: CodeBlockedTopic, Message: fmt.Sprintf("Your team does not allow the topic %q.", topic)}
}

// GuardrailRefused is for a request, or an answer, that a policy does not allow.
func GuardrailRefused(message string, isQuestion bool) *Error {
	status := http.StatusUnprocessableEntity
	if isQuestion {
		status = http.StatusBadRequest // the caller can change it
	}
	return &Error{Status: status, Code: CodeGuardrailRefused, Message: message}
}

// WrongFormat means that the model's answer does not follow the JSON schema that the caller sent.
func WrongFormat(message string) *Error {
	return &Error{Status: http.StatusUnprocessableEntity, Code: CodeWrongFormat, Message: message}
}

// BudgetExceeded is for a team that has nothing left. retryAfter is 0 if the budget never begins anew.
func BudgetExceeded(message string, retryAfter time.Duration) *Error {
	return &Error{Status: http.StatusTooManyRequests, Code: CodeBudgetExceeded, Message: message, RetryAfter: retryAfter}
}

// TooManyRequests is for a caller who has reached a limit.
func TooManyRequests(message string, retryAfter time.Duration) *Error {
	return &Error{Status: http.StatusTooManyRequests, Code: CodeRateLimitExceeded, Message: message, RetryAfter: retryAfter}
}

// AllProvidersFailed means that every model of the route was tried or is resting.
func AllProvidersFailed(retryAfter time.Duration) *Error {
	return &Error{Status: http.StatusServiceUnavailable, Code: CodeAllProvidersFailed, RetryAfter: retryAfter,
		Message: "No provider could answer. Please try again."}
}

// Unavailable is a fault on our side, and never the caller's.
func Unavailable(message string, retryAfter time.Duration) *Error {
	return &Error{Status: http.StatusServiceUnavailable, Code: CodeServiceUnavailable, Message: message, RetryAfter: retryAfter}
}

// ErrorBody is how an Error looks in JSON.
type ErrorBody struct {
	Error ErrorDetails `json:"error"`
}

// ErrorDetails is the inside of an ErrorBody.
type ErrorDetails struct {
	Message string  `json:"message"`
	Type    string  `json:"type"`
	Param   *string `json:"param"` // null when no single field is wrong
	Code    string  `json:"code"`
}

// Body prepares the error for sending.
func (problem *Error) Body() ErrorBody {
	details := ErrorDetails{Message: problem.Message, Type: errorType(problem.Status), Code: problem.Code}
	if problem.Param != "" {
		details.Param = &problem.Param
	}
	return ErrorBody{Error: details}
}

// errorType is OpenAI's rougher grouping of errors. It follows from the status.
func errorType(status int) string {
	switch status {
	case http.StatusUnauthorized:
		return "authentication_error"
	case http.StatusForbidden:
		return "permission_error"
	case http.StatusTooManyRequests:
		return "rate_limit_error"
	}
	if status >= http.StatusInternalServerError {
		return "server_error"
	}
	return "invalid_request_error"
}
