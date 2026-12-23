package config

import (
	"cmp"
	"slices"
)

// Choice is a name that a team may ask for.
type Choice struct {
	Name  string
	Owner string // the provider of a model, or "tomato" for a route
}

const routesBelongTo = "tomato"

// ChoicesFor lists the models and routes that a team may use, sorted by name.
func (settings *Settings) ChoicesFor(team *Team) []Choice {
	choices := map[string]Choice{}
	for _, routes := range []map[string]*Route{settings.sharedRoutes, team.ownRoutes} {
		for name, route := range routes {
			if slices.ContainsFunc(route.Targets, func(target Target) bool { return team.MayUse(target.Model) }) {
				choices[name] = Choice{Name: name, Owner: routesBelongTo}
			}
		}
	}
	for name, model := range settings.models { // last, because a model wins over a route with the same name
		if team.MayUse(model) {
			choices[name] = Choice{Name: name, Owner: model.Facts.Provider}
		}
	}

	var sorted []Choice
	for _, choice := range choices {
		sorted = append(sorted, choice)
	}
	slices.SortFunc(sorted, func(a, b Choice) int { return cmp.Compare(a.Name, b.Name) })
	return sorted
}
