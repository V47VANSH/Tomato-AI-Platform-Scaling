package pipeline

import (
	"context"
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/routing"
)

// Explanation says where a request would go at this moment, and why.
type Explanation struct {
	Route    string
	Strategy string
	Outlooks []Outlook // first the models that would be asked, in their order, and then those left out
	NotShown int       // models of another team's route. How it is built is that team's business

	Refusal *chat.Error // what the caller would hear before any model is asked. nil: nothing
}

// Outlook is what would happen to one model.
type Outlook struct {
	Model     *config.Model
	IsAsked   bool // when its turn comes. False: it is left out
	Reason    routing.Reason
	Breaker   string
	RestsFor  time.Duration // 0: it may be asked now
	FirstWord time.Duration // how long it needed lately. 0: not known
}

// The reasons of this package. Those about abilities are in internal/routing.
const (
	Named        routing.Reason = "named"        // the caller wants exactly this one
	Conversation routing.Reason = "conversation" // it answered this conversation before
	SlowLately   routing.Reason = "slow"         // so it went to the end
	ByStrategy   routing.Reason = "strategy"     // the strategy of the route gave it this place

	TooSensitive    routing.Reason = "data_level"
	ConditionNotMet routing.Reason = "condition"
	OnlyFirst       routing.Reason = "never_stand_in"
	OtherKind       routing.Reason = "kind"
)

// Explain goes the same way as a real request, up to the moment when the first model would be asked. Nobody is asked, nothing
// is paid and there is no trace. Budgets and rate limits are not looked at, because looking would count.
func (pipeline *Pipeline) Explain(ctx context.Context, question Question) Explanation {
	question.FailingProvider = "" // that is for trying out failures, and here nothing can fail
	question.DataLevel = pipeline.levelOf(ctx, question)
	request, _, problem := inspect(question.Request, question.Caller.Key.Team)
	if problem != nil {
		return Explanation{Refusal: problem}
	}
	question.Request = request.request

	var story story
	choices, problem := pipeline.choose(ctx, question, &story)
	explanation := Explanation{Route: story.route, Strategy: story.strategy, Refusal: problem}
	for position, choice := range choices {
		reason := pipeline.whyHere(position, choice.model, story)
		explanation.Outlooks = append(explanation.Outlooks, pipeline.outlook(question, choice.model, true, reason))
	}
	for _, target := range story.considered {
		isAsked := slices.ContainsFunc(choices, func(choice choice) bool { return choice.model == target.Model })
		if !isAsked {
			reason, isNoted := story.leftOut[target.Model.Name]
			if !isNoted {
				reason = OtherKind // the only reason that concerns the whole route and not one model
			}
			explanation.Outlooks = append(explanation.Outlooks, pipeline.outlook(question, target.Model, false, reason))
		}
	}

	if owner := ownerOf(story.through); owner != "" && owner != question.Caller.Key.Team.ID {
		explanation.hideStandIns()
	}
	return explanation
}

// whyHere says why a model has its place in the order.
func (pipeline *Pipeline) whyHere(position int, model *config.Model, story story) routing.Reason {
	switch {
	case position == 0 && story.strategy == direct:
		return Named
	case story.keptModel == model.Name:
		return Conversation
	case story.through.SlowAfter > 0 && pipeline.speeds.IsSlow(model.Name, time.Now(), story.through.SlowAfter):
		return SlowLately
	}
	return ByStrategy
}

func (pipeline *Pipeline) outlook(question Question, model *config.Model, isAsked bool, reason routing.Reason) Outlook {
	now := time.Now()
	breaker := pipeline.breakerFor(question, model)
	firstWord, _ := pipeline.speeds.FirstWord(model.Name, now)
	outlook := Outlook{Model: model, IsAsked: isAsked, Reason: reason, Breaker: breaker.State(now), FirstWord: firstWord}
	if availableAt := breaker.AvailableAt(); availableAt.After(now) {
		outlook.RestsFor = availableAt.Sub(now)
	}
	return outlook
}

// WouldAnswer returns the first model that may be asked and is not resting. nil: there is none.
func (explanation Explanation) WouldAnswer() *config.Model {
	for _, outlook := range explanation.Outlooks {
		if outlook.IsAsked && outlook.RestsFor == 0 {
			return outlook.Model
		}
	}
	return nil
}

// hideStandIns leaves only the model that would answer, and one that was asked by its name. The caller would see both in the
// headers of a real answer.
func (explanation *Explanation) hideStandIns() {
	answers := explanation.WouldAnswer()
	all := explanation.Outlooks
	explanation.Outlooks = slices.DeleteFunc(slices.Clone(all), func(outlook Outlook) bool {
		return outlook.Model != answers && outlook.Reason != Named
	})
	explanation.NotShown = len(all) - len(explanation.Outlooks)
}

func ownerOf(route *config.Route) string {
	if route == nil {
		return ""
	}
	return route.TeamID
}
