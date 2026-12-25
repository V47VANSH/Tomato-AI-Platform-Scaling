package pipeline

import (
	"cmp"
	"fmt"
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
func (pipeline *Pipeline) choose(question Question, story *story) ([]*config.Model, *chat.Error) {
	caller, name, now := question.Caller.Key, question.Request.Model, time.Now()
	permit, isKnown := caller.Access.Find(name)
	named, route := permit.Model, cmp.Or(permit.Route, caller.Team.DefaultRoute)

	story.route, story.strategy = route.Name, route.StrategyName
	if named != nil {
		story.strategy = direct
	}
	if isKnown && !permit.IsValid(now) {
		return nil, notAllowed(name)
	}
	if question.Request.Task != "" {
		return pipeline.chooseForTask(question, permit, story)
	}
	if named != nil && named.Kind != config.Chat {
		return nil, wrongKind(name, named.Kind)
	}
	mayUseRoute := permit.Route != nil || caller.Access.MayUse(route, now)
	if !mayUseRoute && named == nil {
		return nil, notAllowed(route.Name)
	}

	needs := estimateNeeds(question.Request)
	var models []*config.Model
	if named != nil {
		if needs.Tools && !named.Facts.SupportsTools {
			return nil, chat.InvalidRequest("tools", fmt.Sprintf("The model %q cannot use tools.", name))
		}
		models = append(models, named)
	}

	var allowed []config.Target
	if mayUseRoute {
		allowed = route.TargetsFor(caller.Team, now)
	}
	for _, model := range pipeline.order(question, route.Strategy, allowed, needs) {
		if model != named {
			models = append(models, model)
		}
	}
	if len(models) > 0 && models[0].Kind != config.Chat { // all models of a route are of one kind
		return nil, wrongKind(name, models[0].Kind)
	}
	if len(models) > 0 {
		return models, nil
	}

	switch {
	case len(route.Targets) == 0:
		return nil, chat.Unavailable("No model of this route is switched on at the moment.", nothingSwitchedOn)
	case len(allowed) == 0:
		return nil, notAllowed(name)
	default:
		return nil, chat.InvalidRequest("tools", fmt.Sprintf("No model of the route %q can use tools.", route.Name))
	}
}

func notAllowed(name string) *chat.Error {
	return chat.PermissionDenied(fmt.Sprintf("You may not use %q. You can ask for access in the console.", name))
}

// order lets the route's strategy decide. It works on facts about the models, so we translate there and back.
func (pipeline *Pipeline) order(question Question, strategy routing.Strategy, targets []config.Target, needs routing.Needs) []*config.Model {
	byName := map[string]*config.Model{}
	var candidates []routing.Candidate
	for position, target := range targets {
		candidate := target.Model.Facts // a copy
		candidate.Position, candidate.Weight = position, target.Weight
		candidates = append(candidates, candidate)
		byName[target.Model.Name] = target.Model
	}

	situation := routing.Situation{
		Needs:   needs,
		Session: cmp.Or(question.Session, question.ID), // without a name, each request is a conversation of its own
		FirstWord: func(model string) (time.Duration, bool) {
			return pipeline.speeds.FirstWord(model, time.Now())
		},
	}
	var models []*config.Model
	for _, candidate := range strategy.Order(routing.Capable(candidates, needs), situation) {
		models = append(models, byName[candidate.Model])
	}
	return models
}
