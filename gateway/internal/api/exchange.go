package api

import (
	"encoding/json/v2"
	"log/slog"
	"math"
	"net/http"
	"strconv"
	"time"
	"uuid"

	"tomato-ai-platform/gateway/internal/anthropic"
	"tomato-ai-platform/gateway/internal/chat"
)

// longestWrite is how long a piece may wait for a caller who does not read. Without it, a caller could hold a place, and a
// connection to a provider, for as long as they like.
const longestWrite = 30 * time.Second

// exchange is one call from outside: what came in, what goes out, and what the log will say about it.
type exchange struct {
	response  http.ResponseWriter
	request   *http.Request
	id        string // joins our log line, the caller's answer and, later, the trace
	arrivedAt time.Time
	status    int
	failure   string // the code of what went wrong, also after status 200

	speaksAnthropic bool // errors must have that format, and the key may stand in "x-api-key"

	// For the trace. Both end when the answer begins.
	ours      time.Duration // the part of the time that is not the providers'
	firstWord time.Duration // since the request arrived

	notes []any // more for the log line, as name, value, name, value. Never text of the conversation
}

func newExchange(response http.ResponseWriter, request *http.Request) *exchange {
	id := uuid.NewV7().String() // its first half is the time, so that ids sort by age
	response.Header().Set("X-Request-Id", id)
	return &exchange{response: response, request: request, id: id, arrivedAt: time.Now()}
}

// note adds something to the log line.
func (exchange *exchange) note(name string, value any) {
	exchange.notes = append(exchange.notes, name, value)
}

// begin sends the status and the headers. After it, only the body can follow.
func (exchange *exchange) begin(status int, contentType string) {
	exchange.status = status
	exchange.response.Header().Set("Content-Type", contentType)
	exchange.response.WriteHeader(status)
}

// sendJSON sends a whole answer.
func (exchange *exchange) sendJSON(status int, value any) {
	text, err := json.Marshal(value)
	if err != nil {
		slog.Error("an answer could not be turned into JSON", "request_id", exchange.id, "error", err)
		exchange.refuse(chat.Unavailable("The answer could not be prepared.", 0))
		return
	}
	exchange.response.Header().Set("Content-Length", strconv.Itoa(len(text)))
	exchange.begin(status, "application/json")
	exchange.write(text)
}

// write sends bytes now, and not when enough of them have come together.
func (exchange *exchange) write(data []byte) (isDelivered bool) {
	connection := http.NewResponseController(exchange.response)
	// Only the pretend connection of a test cannot have a time limit. The limit must go away afterwards, because the same
	// connection serves the caller's next request.
	_ = connection.SetWriteDeadline(time.Now().Add(longestWrite))
	defer func() { _ = connection.SetWriteDeadline(time.Time{}) }()

	_, err := exchange.response.Write(data)
	if err == nil {
		err = connection.Flush()
	}
	if err != nil {
		exchange.failure = codeCallerLeft
		exchange.note("not_delivered", err.Error())
	}
	return err == nil
}

// credential is what the caller proves with who they are, as the header "Authorization" would have it. Programs for
// Anthropic's format send the key in a header of their own, or in both.
func (exchange *exchange) credential() string {
	header := exchange.request.Header
	if key := header.Get("X-Api-Key"); key != "" && header.Get("Authorization") == "" && exchange.speaksAnthropic {
		return "Bearer " + key
	}
	return header.Get("Authorization")
}

// refuse sends an error in the format of the caller.
func (exchange *exchange) refuse(problem *chat.Error) {
	exchange.failure = problem.Code
	exchange.note("error", problem.Code)
	if problem.RetryAfter > 0 {
		// Whole seconds, rounded up: whoever comes back too early is refused again.
		seconds := int(math.Ceil(problem.RetryAfter.Seconds()))
		exchange.response.Header().Set("Retry-After", strconv.Itoa(seconds))
	}
	if exchange.speaksAnthropic {
		exchange.sendJSON(problem.Status, anthropic.WriteError(problem, exchange.id))
		return
	}
	exchange.sendJSON(problem.Status, problem.Body())
}
