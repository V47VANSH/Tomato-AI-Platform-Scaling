package api

import (
	"cmp"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/prompts"
)

const (
	largestBody    = 10 << 20 // 10 MB, enough for a few pictures
	longestUpload  = 30 * time.Second
	longestSession = 128

	dataLevelHeader = "X-Tomato-Data-Level" // how sensitive the request is, if the caller knows
	cacheHeader     = "X-Tomato-Cache"      // the caller can say "bypass", and we say what came of it

	// comeBackSoon is for a gateway that is full. A place becomes free within moments.
	comeBackSoon = time.Second
)

// dialect is a format in which callers ask. Everything between reading the question and writing the answer is the same.
type dialect struct {
	read      readBodyAs
	sendWhole func(exchange *exchange, answer pipeline.Answer)
	send      func(exchange *exchange, answer pipeline.Answer, request chat.Request) // piece by piece
}

var openAI = dialect{
	read: func(_ *exchange, body []byte) (chat.Request, *chat.Error) { return chat.ReadRequest(body) },
	sendWhole: func(exchange *exchange, answer pipeline.Answer) {
		answer.Whole.Model = answer.Model.Name
		exchange.sendJSON(http.StatusOK, answer.Whole)
	},
	send: func(exchange *exchange, answer pipeline.Answer, request chat.Request) {
		exchange.sendStream(answer.Stream, request.WantsUsage())
	},
}

// answerChat serves POST /v1/chat/completions.
func (server *Server) answerChat(exchange *exchange) {
	server.answerIn(openAI, exchange)
}

func (server *Server) answerIn(dialect dialect, exchange *exchange) {
	caller, leave, problem := server.enter(exchange)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer leave()

	question, problem := readQuestion(exchange, caller, dialect.read)
	if problem != nil {
		exchange.refuse(problem)
		return
	}

	answer, problem := server.pipeline.Ask(exchange.request.Context(), question)
	exchange.noteAttempts(answer)
	exchange.noteFindings(answer.Findings)
	exchange.describeLimit(answer)
	// All three run after the last word has left: first Finish, then the trace, then a copy for a shadow. Only the empty piece that closes a stream comes
	// after them, because Go sends it when this function returns. So a gateway that stops waits for them too.
	defer func() {
		server.traces.Add(exchange.describe(answer))
		server.copyLater(question, answer)
	}()
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer answer.Finish(exchange.request.Context())
	exchange.describeAnswer(answer)
	if answer.Stream != nil {
		dialect.send(exchange, answer, question.Request)
		return
	}
	exchange.noteUsage(answer.Whole.Usage)
	exchange.response.Header().Set("X-Tomato-Cost-Micro-Inr", strconv.FormatInt(answer.Cost(), 10))
	dialect.sendWhole(exchange, answer)
}

// enter lets a request in, or says why not. Whoever is let in must call leave at the end. The order of its steps matters:
// the cheap checks come first, so that a request that will be refused costs little.
func (server *Server) enter(exchange *exchange) (caller auth.Caller, leave func(), problem *chat.Error) {
	var taken []func()
	leave = func() {
		for _, giveBack := range taken {
			giveBack()
		}
	}
	refuse := func(problem *chat.Error) (auth.Caller, func(), *chat.Error) {
		leave()
		return auth.Caller{}, nil, problem
	}

	giveBack, isTaken := server.places.Take(1)
	if !isTaken {
		return refuse(chat.Unavailable("The gateway is full. Please try again in a moment.", comeBackSoon))
	}
	taken = append(taken, giveBack)

	caller, problem = auth.Check(exchange.request.Context(), server.settings, server.readProof(exchange), time.Now())
	if problem != nil {
		return refuse(problem)
	}
	exchange.note("team_id", caller.Key.Team.ID)
	if caller.Key.ID != nil {
		exchange.note("key_id", *caller.Key.ID)
	} else {
		exchange.note("person_id", caller.Key.ActorID) // came with a pass from the console
	}

	giveBack, isTaken = server.shares.Take(caller.Key.Team.ID)
	if !isTaken {
		return refuse(chat.Unavailable("Your team has too many requests in progress. Please try again in a moment.", comeBackSoon))
	}
	taken = append(taken, giveBack)

	if caller.IsEvaluation {
		giveBack, isTaken = server.spare.Take(1)
		if !isTaken {
			return refuse(chat.Unavailable("Too many evaluations are running. Live requests go first.", comeBackSoon))
		}
		taken = append(taken, giveBack)
	}

	giveBack, isTaken = server.bodies.Take(expectedSize(exchange.request))
	if !isTaken {
		return refuse(chat.Unavailable("The gateway is full. Please try again in a moment.", comeBackSoon))
	}
	taken = append(taken, giveBack)
	return caller, leave, nil
}

// expectedSize is what a body may take from our memory. A caller who does not say how long it is gets counted with the
// most.
func expectedSize(request *http.Request) int64 {
	if request.ContentLength == -1 { // Go's sign for "not said"
		return largestBody
	}
	return min(request.ContentLength, largestBody)
}

type readBodyAs = func(exchange *exchange, body []byte) (chat.Request, *chat.Error)

func readQuestion(exchange *exchange, caller auth.Caller, read readBodyAs) (pipeline.Question, *chat.Error) {
	header := exchange.request.Header
	failingProvider, problem := pipeline.ReadChaos(header.Get("X-Tomato-Chaos"))
	if problem != nil {
		return pipeline.Question{}, problem
	}
	about, problem := ReadAbout(header, caller.Key)
	if problem != nil {
		return pipeline.Question{}, problem
	}
	body, problem := readBody(exchange, largestBody)
	if problem != nil {
		return pipeline.Question{}, problem
	}
	request, problem := read(exchange, body)
	if problem != nil {
		return pipeline.Question{}, problem
	}
	promptVersion, problem := prompts.Use(&request, caller.Key, time.Now())
	if problem != nil {
		return pipeline.Question{}, problem
	}
	return pipeline.Question{
		ID: exchange.id, PromptVersion: promptVersion, Caller: caller, Request: request, ArrivedAt: exchange.arrivedAt,
		Session: about.Session, Labels: about.Labels, DataLevel: about.DataLevel, FailingProvider: failingProvider,
		SkipsCache: header.Get(cacheHeader) == "bypass",
	}, nil
}

// About is what a caller says about a request in its headers.
type About struct {
	Session   string // of a conversation. Empty: none
	Labels    map[string]string
	DataLevel config.DataLevel // at least that of the key
}

// ReadAbout reads the headers that are the same for models and for tools.
func ReadAbout(header http.Header, key *config.Key) (About, *chat.Error) {
	session := cmp.Or(header.Get("X-Tomato-Session"), header.Get("X-Claude-Code-Session-Id"))
	if len(session) > longestSession {
		return About{}, chat.InvalidRequest("X-Tomato-Session", fmt.Sprintf("A session name has at most %d characters.", longestSession))
	}
	labels, problem := readLabels(header.Get(labelsHeader))
	if problem != nil {
		return About{}, problem
	}
	claimed := config.DataLevel(header.Get(dataLevelHeader))
	if claimed != "" && !claimed.IsKnown() {
		return About{}, chat.InvalidRequest(dataLevelHeader, "The level is public, internal, confidential or restricted.")
	}
	return About{Session: session, Labels: labels, DataLevel: key.LevelOf(claimed)}, nil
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
	header.Set(cacheHeader, nameForCaller(answer.CacheResult))

	// A standard header, which browsers show in their developer tools. The first number is the delay that we add.
	providers := answer.WaitedForProviders()
	exchange.firstWord = time.Since(exchange.arrivedAt)
	exchange.ours = exchange.firstWord - providers
	header.Set("Server-Timing", fmt.Sprintf("gateway;dur=%.1f, provider;dur=%.1f", milliseconds(exchange.ours), milliseconds(providers)))
}

// nameForCaller: they need not know how we have recognised a question.
func nameForCaller(result cache.Result) string {
	switch result {
	case cache.SameWords, cache.OtherWords:
		return "hit"
	case cache.Missed:
		return "miss"
	default:
		return "bypass"
	}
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
