package api

import (
	"fmt"
	"io"
	"net/http"
	"strconv"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
)

const (
	largestBody    = 10 << 20 // 10 MB, enough for a few pictures
	longestUpload  = 30 * time.Second
	longestSession = 128

	// comeBackSoon is for a gateway that is full. A place becomes free within moments.
	comeBackSoon = time.Second
)

// answerChat serves POST /v1/chat/completions. The order of its steps matters: the cheap checks come first, so that a
// request that will be refused costs little.
func (server *Server) answerChat(exchange *exchange) {
	giveBack, isTaken := server.places.Take(1)
	if !isTaken {
		exchange.refuse(chat.Unavailable("The gateway is full. Please try again in a moment.", comeBackSoon))
		return
	}
	defer giveBack()

	header := exchange.request.Header
	caller, problem := auth.Check(exchange.request.Context(), server.settings, header.Get("Authorization"), time.Now())
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	exchange.note("team_id", caller.Key.Team.ID)
	if caller.Key.ID != nil {
		exchange.note("key_id", *caller.Key.ID)
	} else {
		exchange.note("person_id", caller.Key.ActorID) // came with a pass from the console
	}

	giveShareBack, isTaken := server.shares.Take(caller.Key.Team.ID)
	if !isTaken {
		exchange.refuse(chat.Unavailable("Your team has too many requests in progress. Please try again in a moment.", comeBackSoon))
		return
	}
	defer giveShareBack()

	size := expectedSize(exchange.request)
	giveMemoryBack, isTaken := server.bodies.Take(size)
	if !isTaken {
		exchange.refuse(chat.Unavailable("The gateway is full. Please try again in a moment.", comeBackSoon))
		return
	}
	defer giveMemoryBack()

	question, problem := readQuestion(exchange, caller)
	if problem != nil {
		exchange.refuse(problem)
		return
	}

	answer, problem := server.pipeline.Ask(exchange.request.Context(), question)
	exchange.noteAttempts(answer)
	exchange.noteFindings(answer.Findings)
	exchange.describeLimit(answer)
	// Both run after the last word has left: first Finish, then the trace. Only the empty piece that closes a stream comes
	// after them, because Go sends it when this function returns. So a gateway that stops waits for them too.
	defer func() { server.traces.Add(exchange.describe(answer)) }()
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer answer.Finish(exchange.request.Context())
	exchange.describeAnswer(answer)
	if answer.Stream != nil {
		exchange.sendStream(answer.Stream, question.Request.WantsUsage())
		return
	}
	answer.Whole.Model = answer.Model.Name
	exchange.noteUsage(answer.Whole.Usage)
	exchange.sendJSON(http.StatusOK, answer.Whole)
}

// expectedSize is what a body may take from our memory. A caller who does not say how long it is gets counted with the
// most.
func expectedSize(request *http.Request) int64 {
	if request.ContentLength == -1 { // Go's sign for "not said"
		return largestBody
	}
	return min(request.ContentLength, largestBody)
}

func readQuestion(exchange *exchange, caller auth.Caller) (pipeline.Question, *chat.Error) {
	header := exchange.request.Header
	failingProvider, problem := pipeline.ReadChaos(header.Get("X-Tomato-Chaos"))
	if problem != nil {
		return pipeline.Question{}, problem
	}
	session := header.Get("X-Tomato-Session")
	if len(session) > longestSession {
		return pipeline.Question{}, chat.InvalidRequest("X-Tomato-Session", fmt.Sprintf("A session name has at most %d characters.", longestSession))
	}

	body, problem := readBody(exchange, largestBody)
	if problem != nil {
		return pipeline.Question{}, problem
	}
	request, problem := chat.ReadRequest(body)
	if problem != nil {
		return pipeline.Question{}, problem
	}
	return pipeline.Question{
		ID: exchange.id, Caller: caller, Request: request, ArrivedAt: exchange.arrivedAt, Session: session, FailingProvider: failingProvider,
	}, nil
}

func readBody(exchange *exchange, largest int64) ([]byte, *chat.Error) {
	// A caller who sends one byte a minute would otherwise hold a place for hours. The limit must go away afterwards, or
	// Go would take a long answer for a dead connection.
	connection := http.NewResponseController(exchange.response)
	_ = connection.SetReadDeadline(time.Now().Add(longestUpload)) // only a test's pretend connection cannot do this
	body, err := io.ReadAll(io.LimitReader(exchange.request.Body, largest+1))
	_ = connection.SetReadDeadline(time.Time{})

	if err != nil {
		return nil, chat.InvalidRequest("", "The body did not arrive completely.")
	}
	if int64(len(body)) > largest {
		return nil, chat.InvalidRequest("", fmt.Sprintf("The body is larger than %d MB.", largest>>20))
	}
	return body, nil
}

// describeAnswer sets the headers that say where an answer came from. They must leave before the first word.
func (exchange *exchange) describeAnswer(answer pipeline.Answer) {
	header := exchange.response.Header()
	header.Set("X-Tomato-Provider", answer.Model.Facts.Provider)
	header.Set("X-Tomato-Model", answer.Model.Name)
	header.Set("X-Tomato-Fallback-Count", strconv.Itoa(answer.Fallbacks))
	header.Set("X-Tomato-Cache", "bypass") // there is no cache yet

	// A standard header, which browsers show in their developer tools. The first number is the delay that we add.
	providers := answer.WaitedForProviders()
	exchange.firstWord = time.Since(exchange.arrivedAt)
	exchange.ours = exchange.firstWord - providers
	header.Set("Server-Timing", fmt.Sprintf("gateway;dur=%.1f, provider;dur=%.1f", milliseconds(exchange.ours), milliseconds(providers)))
}

// describeLimit tells a caller how many more requests they may send in this minute.
func (exchange *exchange) describeLimit(answer pipeline.Answer) {
	if answer.PerMinute == nil || answer.PlacesLeft == nil {
		return
	}
	header := exchange.response.Header()
	header.Set("X-RateLimit-Limit-Requests", strconv.Itoa(*answer.PerMinute))
	header.Set("X-RateLimit-Remaining-Requests", strconv.Itoa(*answer.PlacesLeft))
}

func milliseconds(duration time.Duration) float64 {
	return float64(duration) / float64(time.Millisecond)
}

// noteAttempts tells the log which models were asked and how each attempt went.
func (exchange *exchange) noteAttempts(answer pipeline.Answer) {
	var attempts []string
	for _, attempt := range answer.Attempts {
		attempts = append(attempts, fmt.Sprintf("%s %s %d ms", attempt.Model, attempt.Result, attempt.Took.Milliseconds()))
	}
	exchange.note("attempts", attempts)
}

// noteFindings tells the log what the guardrails found: how many, and never what.
func (exchange *exchange) noteFindings(findings pipeline.Findings) {
	if len(findings.PersonalData) > 0 {
		exchange.note("personal_data", findings.PersonalData)
	}
	if findings.BlockedTopic != "" {
		exchange.note("blocked_topic", findings.BlockedTopic)
	}
	if findings.Repairs > 0 {
		exchange.note("repairs", findings.Repairs)
	}
}

func (exchange *exchange) noteUsage(usage chat.Usage) {
	exchange.note("prompt_tokens", usage.PromptTokens)
	exchange.note("completion_tokens", usage.CompletionTokens)
}
