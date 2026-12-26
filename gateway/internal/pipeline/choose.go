package pipeline

import (
	"cmp"
	"context"
	"fmt"
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/routing"
)

// nothingSwitchedOn is how long a caller should wait when a route has no model left. Somebody has to change a setting.
const nothingSwitchedOn = 30 * time.Second

// choose returns the models to ask, in order. The name in a request can be three things:
//
//   - a model. It is asked first, and the team's default route stands behind it in case it fails (docs/decisions/0032)
//   - a route
//   - anything else, such as "auto". That means the team's default route
//
// Which names a caller knows and may use is in their access list. A name that only another team knows is "anything else".
// It notes in the story by which route and strategy it went.
func (pipeline *Pipeline) choose(ctx context.Context, question Question, story *story) ([]choice, *chat.Error) {
	caller, name, now := question.Caller.Key, question.Request.Model, time.Now()
	permit, isKnown := caller.Access.Find(name)
	named, route := permit.Model, cmp.Or(permit.Route, caller.Team.DefaultRoute)

	story.route, story.strategy = route.Name, route.StrategyName
	if named != nil {
		story.strategy = direct
	}
	if question.shadow != nil {
		return question.chooseShadow(story)
	}
	if isKnown && !permit.IsValid(now) {
		return nil, notAllowed(name)
	}
	if question.Request.Task == chat.Service {
		return chooseService(question, permit, story)
	}
	if question.Request.Task != "" {
		return pipeline.chooseForTask(ctx, question, permit, story)
	}
	if named != nil && named.Kind != config.Chat {
		return nil, wrongKind(name, named.Kind)
	}
	mayUseRoute := permit.Route != nil || caller.Access.MayUse(route, now)
	if !mayUseRoute && named == nil {
		return nil, notAllowed(route.Name)
	}

	needs := estimateNeeds(question.Request)
	var choices []choice
	if named != nil {
		if needs.Tools && !named.Facts.SupportsTools {
			return nil, chat.InvalidRequest("tools", fmt.Sprintf("The model %q cannot use tools.", name))
		}
		if !named.MayGet(question.DataLevel) {
			return nil, tooSensitive(fmt.Sprintf("The model %q", name), question.DataLevel)
		}
		choices = append(choices, choice{model: named})
	}

	var allowed, suiting []config.Target
	var unsuitable *chat.Error
	if mayUseRoute {
		allowed = route.TargetsFor(caller.Team, now)
		story.through, story.considered = route, allowed
		suiting, unsuitable = question.suiting(route, allowed, story)
	}
	choices = append(choices, pipeline.order(ctx, question, route, suiting, needs, story)...)
	choices = withoutDoubles(choices, story)
	if len(choices) > 0 && choices[0].model.Kind != config.Chat { // all models of a route are of one kind
		return nil, wrongKind(name, choices[0].model.Kind)
	}
	if len(choices) > 0 {
		return choices, nil
	}

	switch {
	case len(route.Targets) == 0:
		return nil, chat.Unavailable("No model of this route is switched on at the moment.", nothingSwitchedOn)
	case len(allowed) == 0:
		return nil, notAllowed(name)
	case unsuitable != nil:
		return nil, unsuitable
	default:
		return nil, chat.InvalidRequest("tools", fmt.Sprintf("No model of the route %q can use tools.", route.Name))
	}
}

// suiting returns the models that may get this request, or says why there is none.
func (question Question) suiting(route *config.Route, targets []config.Target, story *story) ([]config.Target, *chat.Error) {
	var suiting []config.Target
	mayAnyGetIt := false
	for _, target := range targets {
		if !target.Model.MayGet(question.DataLevel) {
			story.leaveOut(target.Model.Name, TooSensitive)
			continue
		}
		mayAnyGetIt = true
		if !target.Rules.Suit(question.Caller.Key, question.Labels) {
			story.leaveOut(target.Model.Name, ConditionNotMet)
			continue
		}
		suiting = append(suiting, target)
	}
	switch {
	case len(suiting) > 0:
		return suiting, nil
	case !mayAnyGetIt:
		return nil, tooSensitive(fmt.Sprintf("Every model of the route %q", route.Name), question.DataLevel)
	default:
		return nil, notMeant(route)
	}
}

// withoutDoubles leaves out what comes a second time, and models that only want to be the first choice but are not.
func withoutDoubles(choices []choice, story *story) []choice {
	var kept []choice
	for position, one := range choices {
		isDouble := slices.ContainsFunc(kept, func(other choice) bool { return other.model == one.model })
		switch {
		case isDouble:
		case position > 0 && one.rules.IsNeverStandIn:
			story.leaveOut(one.model.Name, OnlyFirst)
		default:
			kept = append(kept, one)
		}
	}
	return kept
}

func notAllowed(name string) *chat.Error {
	return chat.PermissionDenied(fmt.Sprintf("You may not use %q. You can ask for access in the console.", name))
}

func tooSensitive(who string, level config.DataLevel) *chat.Error {
	return chat.PermissionDenied(fmt.Sprintf("%s is only for data that is less sensitive. This request counts as %s, because of its key, its headers, or something that a tool has said in this conversation.", who, level))
}

func notMeant(route *config.Route) *chat.Error {
	return chat.InvalidRequest("model", fmt.Sprintf("No model of the route %q is meant for this request. The conditions are about the application, its environment and the labels.", route.Name))
}

// order lets the route's strategy decide. It works on facts about the models, so we translate there and back.
func (pipeline *Pipeline) order(ctx context.Context, question Question, route *config.Route, targets []config.Target, needs routing.Needs, story *story) []choice {
	byName := map[string]choice{}
	var candidates []routing.Candidate
	for position, target := range targets {
		candidate := target.Model.Facts // a copy
		candidate.Position, candidate.Weight = position, target.Weight
		candidates = append(candidates, candidate)
		byName[target.Model.Name] = choice{model: target.Model, rules: target.Rules}
	}

	now := time.Now()
	situation := routing.Situation{
		Needs:     needs,
		Session:   cmp.Or(question.Session, question.ID), // without a name, each request is a conversation of its own
		FirstWord: func(model string) (time.Duration, bool) { return pipeline.speeds.FirstWord(model, now) },
	}
	ordered := route.Strategy.Order(routing.Capable(candidates, needs, story.leaveOut), situation)
	if route.SlowAfter > 0 {
		ordered = routing.SlowLast(ordered, func(model string) bool { return pipeline.speeds.IsSlow(model, now, route.SlowAfter) })
	}
	if conversation := conversationIn(question, route); conversation != "" && pipeline.conversations != nil {
		story.keptBy = route
		if model, isKnown := pipeline.conversations.ModelOf(ctx, conversation); isKnown {
			ordered = routing.First(ordered, model) // if it may still be asked
			story.keptModel = model
		}
	}

	var choices []choice
	for _, candidate := range ordered {
		choices = append(choices, byName[candidate.Model])
	}
	return choices
}
