package pipeline

import (
	"context"
	"io"
	"math/rand/v2"
	"net/http"
	"time"
	"uuid"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/records"
	"tomato-ai-platform/gateway/internal/routing"
)

// A route can have a shadow: one more model, that gets a copy of some requests after their caller has the whole answer
// (docs/decisions/0069). Nobody but the report about the route ever sees what it says.

// ShadowFor returns the model that should get a copy of this request, or nil. Call it after the last word has left.
func (answer *Answer) ShadowFor(question Question) *config.Model {
	key, route := question.Caller.Key, answer.story.through
	isLive := answer.Model != nil && answer.story.cached == nil && answer.story.strategy != direct &&
		question.Request.Task == "" && question.FailingProvider == "" && !question.Caller.IsEvaluation
	if !isLive || route == nil || route.TeamID != key.Team.ID { // whoever pays for the copies has to be who wanted them
		return nil
	}
	if stream := answer.story.stream; stream != nil && (!stream.hasEnded || stream.failure != nil) {
		return nil // there is no answer to compare with
	}
	model, percent := route.ShadowFor(key.Team, time.Now())
	if model == nil || rand.IntN(100) >= percent {
		return nil
	}
	return model
}

// AskShadow sends the copy, and describes what came of it. The steps are those of every request, so personal data stays here,
// and the policies and budgets hold. wasAsked is false if one of them has kept the copy back: that says nothing about the
// model.
func (pipeline *Pipeline) AskShadow(ctx context.Context, original Question, shadow *config.Model) (trace records.Trace, wasAsked bool) {
	question := original
	question.ID, question.ArrivedAt, question.shadow = uuid.NewV7().String(), time.Now(), shadow
	key := *original.Caller.Key
	key.PerMinute = nil // the key has sent one request, and not two
	question.Caller.Key = &key

	answer, problem := pipeline.Ask(ctx, question)
	firstWord := time.Since(question.ArrivedAt)
	var broken error
	if answer.Stream != nil {
		broken = listen(answer.Stream)
	}
	if problem == nil {
		answer.Finish(ctx)
	}
	if last := len(answer.Attempts) - 1; last < 0 || answer.Attempts[last].Result == OverLimit || ctx.Err() != nil {
		return records.Trace{}, false
	}

	trace = answer.Trace()
	trace.Kind, trace.ParentRequestID, trace.RequestedModel = "shadow", &original.ID, shadow.Name
	trace.StatusCode, trace.TotalMs = http.StatusOK, inMilliseconds(time.Since(question.ArrivedAt))
	trace.OverheadMs = inMilliseconds(firstWord - answer.WaitedForProviders())
	switch {
	case problem != nil:
		trace.StatusCode, trace.ErrorCode = problem.Status, &problem.Code
	case broken != nil:
		trace.ErrorCode = new("stream_broken")
	}
	if answer.Stream != nil {
		trace.FirstTokenMs = new(inMilliseconds(firstWord))
	}
	return trace, true
}

// listen hears an answer to its end.
func listen(stream interface {
	Next() (chat.Chunk, error)
	Close()
}) error {
	defer stream.Close()
	for {
		if _, err := stream.Next(); err == io.EOF {
			return nil
		} else if err != nil {
			return err
		}
	}
}

// chooseShadow takes the place of all other choices for a copy.
func (question Question) chooseShadow(story *story) ([]choice, *chat.Error) {
	model := question.shadow
	if !model.MayGet(question.DataLevel) {
		return nil, tooSensitive("The model for copies", question.DataLevel)
	}
	needs := estimateNeeds(question.Request)
	isTooLong := needs.InputTokens+needs.OutputTokens > model.Facts.ContextWindow
	if len(routing.Capable([]routing.Candidate{model.Facts}, needs, story.leaveOut)) == 0 || isTooLong {
		return nil, chat.InvalidRequest("", "The model for copies cannot answer such a request.")
	}
	return []choice{{model: model}}, nil
}

// isExtra says whether we have made this request ourselves. It costs money like any other, and is not one more of the caller.
func (question Question) isExtra() bool { return question.isCheck || question.shadow != nil }

// canWait says whether nobody is waiting for the answer. Then it leaves room for those who are.
func (question Question) canWait() bool {
	return question.Caller.IsEvaluation || question.shadow != nil
}

// skipOutside takes away the checks that ask somebody else. They have passed this question a moment ago, and nobody will get
// the answer.
func (guard *guard) skipOutside() {
	var ours []*config.Policy
	for _, policy := range guard.policies {
		if !policy.AsksOutside() {
			ours = append(ours, policy)
		}
	}
	guard.policies = ours
}
