// Package pipeline takes a request through its steps: hide personal data, choose the models, apply the policies, check the
// limits, ask the models one after the other until one answers, and settle what it cost.
//
// It knows nothing about HTTP. internal/api turns a call from outside into a Question, and the Answer into bytes.
package pipeline

import (
	"context"
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/overload"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/resilience"
	"tomato-ai-platform/gateway/internal/routing"
)

// latestStart is when we stop trying: no attempt begins later than this after the request arrived. One attempt takes a
// minute at most, so nobody waits longer than 90 seconds (docs/decisions/0029). Only providers with Anthropic's format may
// take longer (0043).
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
	conversations Conversations // nil: each request is on its own
	approvals     Approvals
	levels        Levels // nil: nothing is remembered about results of tools
	cache         Cache  // nil: there is none
}

// Parts are what a pipeline needs from outside.
type Parts struct {
	PlacesPerModel int // how many requests one model may work on
	Limiter        Limiter
	Book           Book
	Conversations  Conversations // may be nil
	Approvals      Approvals     // nil: a call that needs a person is refused
	Levels         Levels        // may be nil
	Cache          Cache         // may be nil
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
		conversations: parts.Conversations,
		approvals:     parts.Approvals,
		levels:        parts.Levels,
		cache:         parts.Cache,
	}
}

// Question is a request, with all that we know about it.
type Question struct {
	ID        string // of the request. It must never be used twice, because the money is counted by it
	Caller    auth.Caller
	Request   chat.Request
	ArrivedAt time.Time

	PromptVersion string // the id of the saved text that its first messages are from. Empty: none

	// Session keeps a conversation with one model, if its route wants that. Empty: the caller named none.
	Session string

	// Labels are what the caller says about the request, such as "region": "south". The rules of a route can ask for them.
	Labels map[string]string

	// DataLevel says how sensitive the request is. Only models that may get such data are asked.
	DataLevel config.DataLevel

	// FailingProvider is the one that the chaos header wants to fail. Usually empty.
	FailingProvider string

	SkipsCache bool // the caller wants an answer of a model, and not one that is kept

	isCheck bool          // a policy asks, and not the caller
	shadow  *config.Model // this is a copy, only for this model. nil: it is not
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
	Attempts  []Attempt // none if the answer came from the cache
	Findings  Findings

	CacheResult cache.Result // empty: the cache was not asked

	PerMinute  *int // what the key may send in a minute. nil: no limit
	PlacesLeft *int // of these. nil: not known

	bill     *bill                 // nil until the request is admitted
	choice   choice                // that answered
	remember func(context.Context) // which model answered this conversation
	keep     func()                // the answer, for others
	guard    *guard                // nil until the models are chosen
	story    story                 // for the trace
}

// Attempt is one try with one model.
type Attempt struct {
	Model    string
	Provider string
	Result   string // "answered", "skipped", or a providers.FailureKind
	Status   int    // of the provider's answer. 0: there was none
	Breaker  string // its state when the attempt began
	Took     time.Duration

	failure *providers.Failure // nil: it answered, or was not asked
}

// The results of an attempt that are no failure.
const (
	Answered = "answered"
	Skipped  = "skipped" // the model is resting, broken or full. It was not asked

	OverLimit = "over_limit" // a limit for this model has nothing left. It was not asked
)

// Ask gets the answer.
func (pipeline *Pipeline) Ask(ctx context.Context, question Question) (Answer, *chat.Error) {
	var answer Answer
	problem := pipeline.answer(ctx, question, &answer)
	if problem != nil {
		answer.keep = nil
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
	if answer.remember != nil {
		answer.remember(ctx)
	}
	if answer.keep != nil {
		answer.keep()
	}
}

// answer is the list of steps. The cheap ones come first, and nothing leaves before the guardrails have seen it.
func (pipeline *Pipeline) answer(ctx context.Context, question Question, answer *Answer) *chat.Error {
	question.DataLevel = pipeline.levelOf(ctx, question)
	request, findings, problem := inspect(question.Request, question.Caller.Key.Team)
	answer.Findings = findings
	route := question.Caller.Key.Team.DefaultRoute
	answer.story = story{question: question, hidden: request.hidden, wantStream: question.Request.Stream, route: route.Name, strategy: route.StrategyName}
	answer.story.question.Request = request.request
	if problem != nil {
		return problem
	}
	wantsStream := question.Request.Stream
	question.Request = request.request // from here on without personal data
	if request.call != nil {
		question.Request.Call = request.call
		question.DataLevel = question.DataLevel.AtLeast(request.level)
		answer.story.question.DataLevel = question.DataLevel
	}
	if request.format != nil {
		question.Request.Stream = false // an answer can only be checked when it is whole
	}

	choices, problem := pipeline.choose(ctx, question, &answer.story)
	if problem != nil {
		return problem
	}
	if problem := pipeline.applyPolicies(&question, &request, choices, answer); problem != nil {
		return problem
	}
	if question.shadow != nil {
		answer.guard.skipOutside()
	}
	if answer.guard.asksOutside() {
		question.Request.Stream = false
	}
	if problem := pipeline.openBill(ctx, question, choices[0], answer); problem != nil {
		return problem
	}
	if problem := pipeline.checkQuestionOutside(ctx, question, answer.guard); problem != nil {
		return problem
	}
	if pipeline.findCached(ctx, question, request, choices, answer) {
		whole, problem := answer.guard.guardAnswer(*answer.Whole, answer.Model.Name) // a policy can be newer than the answer
		if problem != nil {
			return problem
		}
		answer.Whole = &whole
		if wantsStream {
			answer.Stream, answer.Whole = replay(whole), nil
		}
		return nil
	}
	if problem := pipeline.askModels(ctx, question, choices, answer); problem != nil {
		return problem
	}
	answer.keep = func() { pipeline.keepForOthers(answer) }
	if answer.Stream != nil {
		guarded := answer.guard.guardStream(answer.story.stream, answer.Model.Name)
		answer.Stream = guardrails.RestoreStream(guarded, request.hidden)
		return nil
	}

	if request.format != nil {
		if problem := pipeline.holdToFormat(ctx, question, request, answer); problem != nil {
			return problem
		}
	}
	whole, problem := answer.guard.guardAnswer(*answer.Whole, answer.Model.Name)
	if problem != nil {
		return problem
	}
	if problem := pipeline.checkAnswerOutside(ctx, question, answer.guard, whole); problem != nil {
		return problem
	}
	if question.Request.Task != chat.Embedding { // which has thousands of numbers and no text
		whole = request.hidden.RestoreAnswer(whole)
	}
	whole.Usage, _ = answer.bill.total() // with a repair, that is more than the last answer
	answer.Whole = &whole
	if wantsStream {
		answer.Stream, answer.Whole = replay(whole), nil
	}
	return nil
}

func (pipeline *Pipeline) askModels(ctx context.Context, question Question, choices []choice, answer *Answer) *chat.Error {
	for position, choice := range choices {
		found, problem := pipeline.askModel(ctx, question, choice, answer)
		if problem != nil {
			return problem
		}
		if found {
			answer.Model, answer.Fallbacks, answer.choice = choice.model, position, choice
			pipeline.rememberLater(answer)
			return nil
		}
	}
	// A route can demand to go on after a refusal. If the last model refuses too, the request is probably wrong, and coming
	// back later would not help.
	if last := answer.Attempts[len(answer.Attempts)-1].failure; last != nil && last.Kind == providers.CallersMistake {
		return explain(last)
	}
	if last := answer.Attempts[len(answer.Attempts)-1]; last.Result == OverLimit {
		return explainRefusal(answer.bill.refusal, question.Caller.Key)
	}
	return chat.AllProvidersFailed(pipeline.soonestRecovery(question, choices))
}

// askModel tries one model, more than once if that may help. found says whether it answered. A problem means that asking other
// models is of no use.
func (pipeline *Pipeline) askModel(ctx context.Context, question Question, choice choice, answer *Answer) (found bool, problem *chat.Error) {
	model := choice.model
	if isAdmitted, problem := pipeline.admitModel(ctx, question, choice, answer.bill); !isAdmitted {
		answer.Attempts = append(answer.Attempts, Attempt{Model: model.Name, Provider: model.Facts.Provider, Result: OverLimit})
		return false, problem
	}
	for tries := 1; ; tries++ {
		if time.Since(question.ArrivedAt) >= latestStart {
			return false, chat.AllProvidersFailed(time.Second)
		}
		permit := pipeline.enter(question, model)
		attempt := Attempt{Model: model.Name, Provider: model.Facts.Provider, Breaker: pipeline.breakerFor(question, model).State(time.Now())}
		if permit == nil {
			attempt.Result = Skipped
			answer.Attempts = append(answer.Attempts, attempt)
			return false, nil
		}

		begin := time.Now()
		failure := pipeline.try(ctx, question, choice, permit, answer)
		attempt.Took = time.Since(begin)
		if failure == nil {
			attempt.Result, attempt.Status = Answered, http.StatusOK
			if answer.Whole != nil && answer.Whole.Reply != nil {
				attempt.Status = answer.Whole.Reply.Status
			}
			answer.Attempts = append(answer.Attempts, attempt)
			return true, nil
		}
		attempt.Result, attempt.Status, attempt.failure = string(failure.Kind), failure.Status, failure
		answer.Attempts = append(answer.Attempts, attempt)

		switch choice.patience().NextAfter(failure, tries) {
		case resilience.NextModel:
			return false, nil
		case resilience.GiveUp:
			return false, explain(failure)
		}
		if !pause(ctx, choice.pause()) {
			return false, callerLeft
		}
	}
}

// try asks the model once. It puts the answer into its place, or returns why there is none.
func (pipeline *Pipeline) try(ctx context.Context, question Question, choice choice, permit *permit, answer *Answer) *providers.Failure {
	model := choice.model
	if question.wantsToFail(model) {
		failure := &providers.Failure{Kind: providers.Chaos, Provider: model.Facts.Provider}
		permit.finish(failure)
		return failure
	}

	request := choice.request(question.Request)
	if request.Task != "" {
		return pipeline.tryTask(ctx, request, model, permit, answer)
	}
	begin := time.Now()
	stream, err := model.Provider.Stream(ctx, request)
	if err != nil {
		failure := asFailure(err)
		permit.finish(failure)
		if failure.Kind == providers.TooSlow { // otherwise only good answers would count
			pipeline.speeds.AddAtLeast(model.Name, time.Now(), time.Since(begin))
		}
		return failure
	}
	pipeline.speeds.Add(model.Name, time.Now(), time.Since(begin))

	watched := &watchedStream{stream: stream, permit: permit, meter: answer.bill.begin(model, request), name: model.Name, begun: time.Now()}
	if question.Request.Stream {
		answer.Stream, answer.story.stream = watched, watched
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

// WaitedForProviders is the part of the time that is not ours.
func (answer Answer) WaitedForProviders() time.Duration {
	var together time.Duration
	if answer.guard != nil {
		together = answer.guard.waited
	}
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
