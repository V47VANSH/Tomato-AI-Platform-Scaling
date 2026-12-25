package config

import (
	"maps"
	"slices"
	"time"
)

// Choice is a name that a caller may ask for.
type Choice struct {
	Name  string
	Owner string // the provider of a model, or "tomato" for a route
	Call  string // for a web service: "POST /search". Empty for models and routes
}

const routesBelongTo = "tomato"

// ProvidersBehind names the providers that a shared route can use, in the order of its models. A provider that is switched
// off is not among them.
func (settings *Settings) ProvidersBehind(sharedRoute string) []string {
	names := []string{} // and not nil, which would become null in JSON
	if route := settings.sharedRoutes[sharedRoute]; route != nil {
		for _, target := range route.Targets {
			if name := target.Model.Facts.Provider; !slices.Contains(names, name) {
				names = append(names, name)
			}
		}
	}
	return names
}

// Choices lists the models, web services and routes that a caller may use now, sorted by name.
func (key *Key) Choices(now time.Time) []Choice {
	names := slices.Concat(slices.Collect(maps.Keys(key.Access.everyone)), slices.Collect(maps.Keys(key.Access.own)))
	slices.Sort(names)
	var choices []Choice
	for _, name := range slices.Compact(names) { // without doubles
		permit, _ := key.Access.Find(name)
		switch {
		case !permit.IsValid(now):
		case permit.Model != nil:
			choice := Choice{Name: name, Owner: permit.Model.Facts.Provider}
			if permit.Model.Kind == Service {
				choice.Call = permit.Model.UpstreamName
			}
			choices = append(choices, choice)
		case len(permit.Route.TargetsFor(key.Team, now)) > 0:
			choices = append(choices, Choice{Name: name, Owner: routesBelongTo})
		}
	}
	return choices
}
