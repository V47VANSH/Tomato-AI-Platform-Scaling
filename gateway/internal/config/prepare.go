package config

import (
	"fmt"

	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/routing"
)

// Connect makes the connection to one provider. key is empty if the provider needs none.
type Connect func(provider ProviderDocument, key string) providers.Provider

// Prepare turns a document into settings, and refuses one that does not fit together.
//
// A whole document is refused because of one mistake. The gateway then stays with the last good settings, and the error is
// in the log. Leaving out only the wrong part would hide it, and a team would notice that something is missing.
func Prepare(document Document, credentials Credentials, connect Connect) (*Settings, error) {
	work := preparation{
		settings: &Settings{
			Version:      document.Version,
			models:       map[string]*Model{},
			sharedRoutes: map[string]*Route{},
			keys:         map[string]*Key{},
		},
		switchedOff: map[string]bool{},
		routes:      map[string]*Route{},
		teams:       map[string]*Team{},
	}

	// Each step uses what the steps before it have prepared.
	work.addModels(document, credentials, connect)
	work.addTeams(document.Teams)
	work.addRoutes(document.Routes)
	work.connectDefaultRoutes(document.Teams)
	work.addKeys(document.Keys, document.Roles)
	if work.problem != nil {
		return nil, fmt.Errorf("settings %s do not fit together: %w", document.Version, work.problem)
	}
	return work.settings, nil
}

// preparation is what the steps share.
type preparation struct {
	settings    *Settings
	switchedOff map[string]bool // models of providers whose key we do not have
	routes      map[string]*Route
	teams       map[string]*Team
	problem     error // the first one
}

// refuse notes a problem. The steps go on after it, because the result is thrown away anyway.
func (work *preparation) refuse(format string, values ...any) {
	if work.problem == nil {
		work.problem = fmt.Errorf(format, values...)
	}
}

func (work *preparation) addModels(document Document, credentials Credentials, connect Connect) {
	providersByName := map[string]ProviderDocument{}
	connections := map[string]providers.Provider{}
	for _, provider := range document.Providers {
		providersByName[provider.Name] = provider
		if key, isThere := credentials.find(provider); isThere {
			connections[provider.Name] = connect(provider, key)
		}
	}

	for _, model := range document.Models {
		provider, exists := providersByName[model.Provider]
		if !exists {
			work.refuse("model %s names the unknown provider %s", model.Name, model.Provider)
			continue
		}
		connection := connections[model.Provider]
		if connection == nil {
			work.switchedOff[model.Name] = true
			continue
		}
		work.settings.models[model.Name] = &Model{
			ID: model.ID, Name: model.Name, UpstreamName: model.UpstreamName, PriceID: model.PriceID,
			IsTest: provider.IsTest, OnlyTeam: textOrNothing(provider.OnlyTeamID), Provider: connection,
			Facts: routing.Candidate{
				Model: model.Name, Provider: model.Provider,
				SupportsTools: model.SupportsTools, SupportsJSONSchema: model.SupportsJSONSchema, ContextWindow: model.ContextWindow,
				InputPrice: model.InputPrice, OutputPrice: model.OutputPrice, Quality: model.Quality,
			},
		}
	}
}

func (work *preparation) addTeams(teams []TeamDocument) {
	for _, team := range teams {
		mode := PersonalDataMode(team.PIIMode)
		if mode != HidePersonalData && mode != RefusePersonalData {
			// Also a copy from before this field existed. Guessing could let a phone number out.
			work.refuse("team %s has the unknown mode %q for personal data", team.ID, team.PIIMode)
		}
		work.teams[team.ID] = &Team{
			ID: team.ID, IsTest: team.IsTest, ownRoutes: map[string]*Route{},
			Budgets: work.readBudgets(team), PersonalData: mode, BlockedTopics: team.BlockedTopics, RepairsSchema: team.SchemaRepair,
		}
	}
}

func (work *preparation) readBudgets(team TeamDocument) []Budget {
	var budgets []Budget
	for _, budget := range team.Budgets {
		period := Period(budget.Period)
		if period != PerDay && period != PerMonth && period != PerTeam {
			work.refuse("team %s has a budget for the unknown period %q", team.ID, budget.Period)
		}
		budgets = append(budgets, Budget{Period: period, MicroRupees: budget.MicroRupees, Tokens: budget.Tokens})
	}
	return budgets
}

func (work *preparation) addRoutes(routes []RouteDocument) {
	for _, document := range routes {
		strategy, exists := routing.Find(document.Strategy)
		if !exists {
			work.refuse("route %s has the unknown strategy %s", document.Name, document.Strategy)
		}
		route := &Route{ID: document.ID, Name: document.Name, StrategyName: document.Strategy, Strategy: strategy, Targets: work.readTargets(document)}
		work.routes[document.ID] = route

		if document.TeamID == nil {
			work.settings.sharedRoutes[document.Name] = route
			continue
		}
		team := work.teams[*document.TeamID]
		if team == nil {
			work.refuse("route %s belongs to the unknown team %s", document.Name, *document.TeamID)
			continue
		}
		team.ownRoutes[document.Name] = route
	}
}

func (work *preparation) readTargets(route RouteDocument) []Target {
	var targets []Target
	for _, target := range route.Targets {
		if work.switchedOff[target.Model] {
			continue
		}
		model := work.settings.models[target.Model]
		if model == nil {
			work.refuse("route %s names the unknown model %s", route.Name, target.Model)
			continue
		}
		targets = append(targets, Target{Model: model, Weight: target.Weight})
	}
	return targets
}

func (work *preparation) connectDefaultRoutes(teams []TeamDocument) {
	for _, team := range teams {
		route := work.routes[team.DefaultRouteID]
		if route == nil {
			work.refuse("team %s has the unknown default route %s", team.ID, team.DefaultRouteID)
		}
		work.teams[team.ID].DefaultRoute = route
	}
}

func (work *preparation) addKeys(keys []KeyDocument, roles []RoleDocument) {
	permissionsOfRole := map[string]map[string]bool{}
	for _, role := range roles {
		permissionsOfRole[role.ID] = asSet(role.Permissions)
	}
	for _, key := range keys {
		team := work.teams[key.TeamID]
		if team == nil {
			work.refuse("key %s belongs to the unknown team %s", key.ID, key.TeamID)
		}
		permissions, exists := permissionsOfRole[key.RoleID]
		if !exists {
			work.refuse("key %s has the unknown role %s", key.ID, key.RoleID)
		}
		work.settings.keys[key.Hash] = &Key{
			ID: key.ID, Team: team, OwnerKind: key.OwnerKind, ActorID: key.ActorID, Application: key.Application, Environment: key.Environment,
			ExpiresAt: key.ExpiresAt, PerMinute: key.RPMLimit,
			uses: asSet(key.Uses), permissions: permissions,
		}
	}
}

func textOrNothing(text *string) string {
	if text == nil {
		return ""
	}
	return *text
}

// asSet makes "is it in the list?" one quick look. Go has no set; a map to true is the usual way.
func asSet(texts []string) map[string]bool {
	set := make(map[string]bool, len(texts))
	for _, text := range texts {
		set[text] = true
	}
	return set
}
