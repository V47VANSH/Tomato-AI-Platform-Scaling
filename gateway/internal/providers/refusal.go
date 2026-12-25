package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// A refusal is an answer that holds an error. The recordings in testdata/ show how much providers differ here.

// ourMistakes are words by which a provider says 400 "bad request" about our key or our model name. The status alone
// would blame the caller.
var ourMistakes = []string{
	"valid api key",    // Gemini: "Please pass a valid API key"
	"valid model id",   // OpenRouter: "no-such-model is not a valid model ID"
	"credit balance",   // Anthropic: "Your credit balance is too low to access the Anthropic API"
	"api usage limits", // Anthropic: "You have reached your specified API usage limits"
}

// longestRest protects us from a provider that sends nonsense. A daily quota is the longest wait that makes sense.
const longestRest = 24 * time.Hour

// refusal is the part of an error answer that we understand.
type refusal struct {
	Code    jsontext.Value `json:"code"` // 503, "503" or "model_not_found", depending on the provider
	Message string         `json:"message"`
}

// readRefusal looks for {"error": {…}}, also when it stands in a list, as Gemini sends it: [{"error": {…}}].
func readRefusal(body []byte) (refusal, bool) {
	type wrapper struct {
		Error *refusal `json:"error"`
	}
	var single wrapper
	if json.Unmarshal(body, &single) == nil && single.Error != nil {
		return *single.Error, true
	}
	var list []wrapper
	if json.Unmarshal(body, &list) == nil && len(list) > 0 && list[0].Error != nil {
		return *list[0].Error, true
	}
	return refusal{}, false
}

// status is the HTTP status inside the error, or 0. A stream that breaks can only report it here, because its real
// status, 200, was sent long before.
func (told refusal) status() int {
	number, err := strconv.Atoi(strings.Trim(string(told.Code), `"`))
	if err != nil {
		return 0
	}
	return number
}

// kindOf decides whose fault a refusal is.
func kindOf(status int, explanation string) FailureKind {
	switch status {
	case http.StatusTooManyRequests:
		return RateLimited
	case http.StatusRequestTimeout:
		return ServerError // the provider gave up on itself
	case http.StatusBadRequest, http.StatusRequestEntityTooLarge, http.StatusUnprocessableEntity:
		if isOurMistake(explanation) {
			return OurMistake
		}
		return CallersMistake
	}
	if status >= http.StatusInternalServerError {
		return ServerError
	}
	// What is left is about the key (401, 403), the account (402), or the address and model (404, redirects).
	return OurMistake
}

func isOurMistake(explanation string) bool {
	lowercase := strings.ToLower(explanation)
	for _, words := range ourMistakes {
		if strings.Contains(lowercase, words) {
			return true
		}
	}
	return false
}

// readRetryAfter understands both forms that HTTP allows: "30", and "Wed, 21 Oct 2026 07:28:00 GMT".
func readRetryAfter(header http.Header, now time.Time) time.Duration {
	text := header.Get("Retry-After")
	if seconds, err := strconv.Atoi(text); err == nil {
		// The limit is applied to the number of seconds, because a huge one would not fit into a Duration.
		return time.Duration(min(max(0, seconds), int(longestRest.Seconds()))) * time.Second
	}
	if moment, err := http.ParseTime(text); err == nil {
		return min(max(0, moment.Sub(now)), longestRest)
	}
	return 0
}
