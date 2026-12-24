// Package pipeline takes a request through its steps: apply the team's guardrails, choose the models, check the limits, ask
// the models one after the other until one answers, and settle what it cost.
//
// It knows nothing about HTTP. internal/api turns a call from outside into a Question, and the Answer into bytes.
package pipeline

import (
	"context"
	"math/rand/v2"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/overload"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/resilience"
	"tomato-ai-platform/gateway/internal/routing"
)

// latestStart is when we stop trying: no attempt begins later than this after the request arrived. One attempt takes a
// minute at most, so nobody waits longer than 90 seconds (docs/decisions/0029).
const latestStart = 30 * time.Second

// Pipeline is shared by all requests. It holds what they learn from each other.
type Pipeline struct {
	breakers      *resilience.Breakers // one for each model
	chaosBreakers *resilience.Breakers // one for each key and model, for failures that the chaos header asked for
	speeds        *routing.Speeds
	places        *overload.Shares // for each model
	tellBroken    TellBroken       // nil if there is nobody to tell
	limiter       Limiter
	book          Book
}

// Parts are what a pipeline needs from outside.
type Parts struct {
	PlacesPerModel int // how many requests one model may work on
	Limiter        Limiter
	Book           Book
}

// New returns a pipeline that has learned nothing yet.
func New(parts Parts) *Pipeline {
	return &Pipeline{
		breakers:      resilience.NewBreakers(),
		chaosBreakers: resilience.NewBreakers(),
		speeds:        routing.NewSpeeds(),
		places:        overload.NewShares(parts.PlacesPerModel),
		limiter:       parts.Limiter,
		book:          parts.Book,
	}
}

// Question is a request, with all that we know about it.
type Question struct {
	ID        string // of the request. It must never be used twice, because the money is counted by it
	Caller    auth.Caller
	Request   chat.Request
	ArrivedAt time.Time

	// Session keeps a conversation with one model, if its route shares the requests by weight.
	Session string

	// FailingProvider is the one that the chaos header wants to fail. Usually empty.
	FailingProvider string
}

// Answer is what came out. Attempts and Findings are filled in even if there is no answer. Whoever gets an answer must call
// Finish when the last byte has left.
type Answer struct {
	Model *config.Model

	// One of the two is set, depending on what the request asked for. The receiver must close the Stream.
	Stream providers.Stream
	Whole  *chat.Completion

	// Fallbacks is how many models were passed over before this one, because they failed or were resting.
	Fallbacks int
	Attempts  []Attempt
	Findings  Findings

	PerMinute  *int // what the key may send in a minute. nil: no limit
	PlacesLeft *int // of these. nil: not known

	bill *bill // nil until the request is admitted
}

// Attempt is one try with one model.
type Attempt struct {
	Model    string
	Provider string
	Result   string // "answered", "skipped", or a providers.FailureKind
	Took     time.Duration
}

// The results of an attempt that are no failure.
const (
	Answered = "answered"
	Skipped  = "skipped" // the model is resting, broken or full. It was not asked
)

// Ask gets the answer.
func (pipeline *Pipeline) Ask(ctx context.Context, question Question) (Answer, *chat.Error) {
	var answer Answer
	problem := pipeline.answer(ctx, question, &answer)
	if problem != nil {
		answer.Finish(ctx) // what was used until here is paid for
		answer.Stream, answer.Whole = nil, nil
	}
	return answer, problem
}

// Finish settles what the answer cost.
func (answer Answer) Finish(ctx context.Context) {
	if answer.bill != nil {
		answer.bill.settle(ctx)
	}
}

// answer is the list of steps. The cheap ones come first, and nothing leaves before the guardrails have seen it.
func (pipeline *Pipeline) answer(ctx context.Context, question Question, answer *Answer) *chat.Error {
	request, findings, problem := inspect(question.Request, question.Caller.Key.Team)
	answer.Findings = findings
	if problem != nil {
		return problem
	}
	wantsStream := question.Request.Stream
	question.Request = request.request // from here on without personal data
	if request.format != nil {
		question.Request.Stream = false // an answer can only be checked when it is whole
	}

	models, problem := pipeline.choose(question)
	if problem != nil {
		return problem
	}
	if problem := pipeline.openBill(ctx, question, models[0], answer); problem != nil {
		return problem
	}
	if problem := pipeline.askModels(ctx, question, models, answer); problem != nil {
		return problem
	}
	if answer.Stream != nil {
		answer.Stream = guardrails.RestoreStream(answer.Stream, request.hidden)
		return nil
	}

	if request.format != nil {
		if problem := pipeline.holdToFormat(ctx, question, request, answer); problem != nil {
			return problem
		}
	}
	whole := request.hidden.RestoreAnswer(*answer.Whole)
	whole.Usage, _ = answer.bill.total() // with a repair, that is more than the last answer
	answer.Whole = &whole
	if wantsStream {
		answer.Stream, answer.Whole = replay(whole), nil
	}
	return nil
}

func (pipeline *Pipeline) askModels(ctx context.Context, question Question, models []*config.Model, answer *Answer) *chat.Error {
	for position, model := range models {
		found, problem := pipeline.askModel(ctx, question, model, answer)
		if problem != nil {
			return problem
		}
		if found {
			answer.Model, answer.Fallbacks = model, position
			return nil
		}
	}
	return chat.AllProvidersFailed(pipeline.soonestRecovery(question, models))
}

// askModel tries one model, twice if that may help. found says whether it answered. A problem means that asking other
// models is of no use.
func (pipeline *Pipeline) askModel(ctx context.Context, question Question, model *config.Model, answer *Answer) (found bool, problem *chat.Error) {
	for isSecondAttempt := false; ; isSecondAttempt = true {
		if time.Since(question.ArrivedAt) >= latestStart {
			return false, chat.AllProvidersFailed(time.Second)
		}
		permit := pipeline.enter(question, model)
		if permit == nil {
			answer.note(model, Skipped, 0)
			return false, nil
		}

		begin := time.Now()
		failure := pipeline.try(ctx, question, model, permit, answer)
		if failure == nil {
			answer.note(model, Answered, time.Since(begin))
			return true, nil
		}
		answer.note(model, string(failure.Kind), time.Since(begin))

		switch resilience.ReactTo(failure.Kind, isSecondAttempt).Next {
		case resilience.NextModel:
			return false, nil
		case resilience.GiveUp:
			return false, explain(failure)
		}
		if !pause(ctx, resilience.PauseBeforeRetry(rand.Float64())) {
			return false, callerLeft
		}
	}
}

// try asks the model once. It puts the answer into its place, or returns why there is none.
func (pipeline *Pipeline) try(ctx context.Context, question Question, model *config.Model, permit *permit, answer *Answer) *providers.Failure {
	if question.wantsToFail(model) {
		failure := &providers.Failure{Kind: providers.Chaos, Provider: model.Facts.Provider}
		permit.finish(failure)
		return failure
	}

	request := question.Request
	request.Model = model.UpstreamName
	begin := time.Now()
	stream, err := model.Provider.Stream(ctx, request)
	if err != nil {
		failure := asFailure(err)
		permit.finish(failure)
		return failure
	}
	pipeline.speeds.Add(model.Name, time.Now(), time.Since(begin))

	watched := &watchedStream{stream: stream, permit: permit, meter: answer.bill.begin(model, request), name: model.Name}
	if question.Request.Stream {
		answer.Stream = watched
		return nil
	}
	defer watched.Close()
	whole, err := providers.Collect(watched)
	if err != nil {
		failure := asFailure(err)
		if failure.Kind != providers.CallerLeft {
			answer.bill.forget() // the caller gets nothing of it, and the next model begins anew
		}
		return failure
	}
	answer.Whole = &whole
	return nil
}

func (question Question) wantsToFail(model *config.Model) bool {
	return question.FailingProvider != "" && question.FailingProvider == model.Facts.Provider
}

func (answer *Answer) note(model *config.Model, result string, took time.Duration) {
	attempt := Attempt{Model: model.Name, Provider: model.Facts.Provider, Result: result, Took: took}
	answer.Attempts = append(answer.Attempts, attempt)
}

// WaitedForProviders is the part of the time that is not ours.
func (answer Answer) WaitedForProviders() time.Duration {
	var together time.Duration
	for _, attempt := range answer.Attempts {
		together += attempt.Took
	}
	return together
}

// pause waits, and returns false if the caller hung up during it.
func pause(ctx context.Context, duration time.Duration) bool {
	select {
	case <-time.After(duration):
		return true
	case <-ctx.Done():
		return false
	}
}
