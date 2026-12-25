package pipeline

import (
	"context"
	"fmt"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// tryTask asks a model once for something that is not a chat. The answer comes in one piece.
func (pipeline *Pipeline) tryTask(ctx context.Context, request chat.Request, model *config.Model, permit *permit, answer *Answer) *providers.Failure {
	worker, canWork := model.Provider.(providers.Worker)
	if !canWork { // Anthropic's format has nothing but chats
		failure := &providers.Failure{Kind: providers.OurMistake, Provider: model.Facts.Provider}
		permit.finish(failure)
		return failure
	}

	meter, begin := answer.bill.begin(model, request), time.Now()
	whole, err := worker.Work(ctx, request)
	if err != nil {
		failure := asFailure(err)
		permit.finish(failure)
		if failure.Kind != providers.CallerLeft {
			answer.bill.forget()
		}
		return failure
	}
	permit.finish(nil)
	pipeline.speeds.Add(model.Name, time.Now(), time.Since(begin))
	if whole.Reply != nil {
		if costs := meter.noteReply(whole.Reply); !costs {
			answer.bill.forget()
		}
		answer.Whole = &whole
		return nil
	}
	if canBeTrue(&whole.Usage) {
		meter.told = &whole.Usage
	}
	for _, choice := range whole.Choices {
		meter.said.add(chat.Delta{Content: choice.Message.Content})
	}
	answer.Whole = &whole
	return nil
}

// chooseForTask returns the models for a request that is not a chat. The team's default route is for chats, so nothing
// stands behind a named model. For embeddings nothing could: the numbers of two models cannot be compared.
func (pipeline *Pipeline) chooseForTask(ctx context.Context, question Question, permit config.Permit, story *story) ([]choice, *chat.Error) {
	kind := config.ModelKind(question.Request.Task)
	if permit.Model != nil {
		story.route, story.strategy = "", direct
		if permit.Model.Kind != kind {
			return nil, wrongKind(question.Request.Model, permit.Model.Kind)
		}
		if !permit.Model.MayGet(question.DataLevel) {
			return nil, tooSensitive(fmt.Sprintf("The model %q", question.Request.Model), question.DataLevel)
		}
		return []choice{{model: permit.Model}}, nil
	}
	if permit.Route == nil {
		return nil, chat.InvalidRequest("model", fmt.Sprintf("There is no default for this. Name a model or a route of the kind %q that you may use.", kind))
	}

	allowed := permit.Route.TargetsFor(question.Caller.Key.Team, time.Now())
	if len(allowed) == 0 {
		return nil, chat.Unavailable("No model of this route is switched on at the moment.", nothingSwitchedOn)
	}
	if other := allowed[0].Model.Kind; other != kind { // all models of a route are of one kind
		return nil, wrongKind(question.Request.Model, other)
	}
	story.through, story.considered = permit.Route, allowed
	suiting, problem := question.suiting(permit.Route, allowed, story)
	if problem != nil {
		return nil, problem
	}
	return withoutDoubles(pipeline.order(ctx, question, permit.Route, suiting, estimateNeeds(question.Request), story), story), nil
}

func wrongKind(name string, kind config.ModelKind) *chat.Error {
	return chat.InvalidRequest("model", fmt.Sprintf("%q is for another kind of request: %s. Each kind has an address of its own.", name, kind))
}
