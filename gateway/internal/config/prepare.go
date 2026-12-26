package config

import (
	"crypto/ed25519"
	"fmt"
	"time"

	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/routing"
)

// Connect makes the connection to one provider.
type Connect func(provider ProviderDocument, secrets Secrets) providers.Provider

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
			members:      map[membership]*Key{},
			agents:       map[string]*Key{},
			passKeys:     map[string]*PassKey{},
			toolDoors:    map[string]*ToolDoor{},
		},
		switchedOff: map[string]bool{},
		models:      map[string]*Model{},
		routes:      map[string]*Route{},
		teams:       map[string]*Team{},
		prompts:     map[string]*Prompt{},
		access:      map[int]*Access{},
		permissions: map[string]map[string]bool{},
	}

	// Each step uses what the steps before it have prepared.
	work.addModels(document, credentials, connect)
	work.addTeams(document.Teams)
	work.addPolicies(document.GuardrailGroups, document.Policies)
	work.addLimits(document.Limits)
	work.addToolRules(document.ToolRules)
	work.addRoutes(document.Routes)
	work.connectDefaultRoutes(document.Teams)
	work.addTools(document, credentials)
	work.addPrompts(document.Prompts)
	work.addAccess(document.Everyone, document.Access)
	work.addRoles(document.Roles)
	work.addKeys(document.Keys)
	work.addMembers(document.Members)
	work.addAgents(document.Agents)
	work.addPassKeys(document.PassKeys)
	if work.problem != nil {
		return nil, fmt.Errorf("settings %s do not fit together: %w", document.Version, work.problem)
	}
	return work.settings, nil
}

// preparation is what the steps share.
type preparation struct {
	settings    *Settings
	switchedOff map[string]bool   // models of providers whose key we do not have, by name and by id
	models      map[string]*Model // this and the next ones by id
	routes      map[string]*Route
	teams       map[string]*Team
	prompts     map[string]*Prompt
	access      map[int]*Access
	permissions map[string]map[string]bool // of each role
	problem     error                      // the first one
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
		if !DataLevel(provider.DataLevel).IsKnown() {
			work.refuse("provider %s has the unknown data level %q", provider.Name, provider.DataLevel)
		}
		if secrets, areThere := credentials.find(provider); areThere {
			connections[provider.Name] = connect(provider, secrets)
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
			work.switchedOff[model.Name], work.switchedOff[model.ID] = true, true
			continue
		}
		if _, isCall := chat.ReadApprovedCall(model.UpstreamName); ModelKind(model.Kind) == Service && !isCall {
			work.refuse("the web service %s has the unknown call %q", model.Name, model.UpstreamName)
		}
		ready := &Model{
			ID: model.ID, Name: model.Name, Kind: ModelKind(model.Kind), UpstreamName: model.UpstreamName, PriceID: model.PriceID,
			DataLevel: DataLevel(provider.DataLevel), IsTest: provider.IsTest, Provider: connection,
			CacheReadPrice: orElse(model.CacheReadPrice, model.InputPrice), CacheWritePrice: orElse(model.CacheWritePrice, model.InputPrice),
			CallPrice: model.CallPrice,
			Facts: routing.Candidate{
				Model: model.Name, Provider: model.Provider,
				SupportsTools: model.SupportsTools, SupportsJSONSchema: model.SupportsJSONSchema, ContextWindow: model.ContextWindow,
				InputPrice: model.InputPrice, OutputPrice: model.OutputPrice, Quality: model.Quality,
			},
		}
		work.settings.models[model.Name], work.models[model.ID] = ready, ready
	}
}

func orElse(price *int64, usual int64) int64 {
	if price == nil {
		return usual
	}
	return *price
}

func (work *preparation) addTeams(teams []TeamDocument) {
	for _, team := range teams {
		mode := PersonalDataMode(team.PIIMode)
		if mode != HidePersonalData && mode != RefusePersonalData {
			// Also a copy from before this field existed. Guessing could let a phone number out.
			work.refuse("team %s has the unknown mode %q for personal data", team.ID, team.PIIMode)
		}
		work.teams[team.ID] = &Team{
			ID: team.ID, IsTest: team.IsTest,
			Budgets: work.readBudgets(team), PersonalData: mode, BlockedTopics: team.BlockedTopics, RepairsSchema: team.SchemaRepair,
			KeepsTexts: team.KeepsTexts,
		}
		if team.Cache != nil {
			work.teams[team.ID].Cache = &cache.Policy{Similarity: team.Cache.Similarity, Lasts: time.Duration(team.Cache.Seconds) * time.Second}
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
		route := &Route{
			ID: document.ID, Name: document.Name, StrategyName: document.Strategy, Strategy: strategy, Targets: work.readTargets(document),
			KeepsModelFor: time.Duration(document.KeepsModelSeconds) * time.Second, SlowAfter: milliseconds(document.SlowAfterMs),
			IsPersonal: document.IsPersonal == nil || *document.IsPersonal, shadow: work.readShadow(document),
		}
		work.routes[document.ID] = route

		if document.TeamID == nil {
			work.settings.sharedRoutes[document.Name] = route
			continue
		}
		if work.teams[*document.TeamID] == nil {
			work.refuse("route %s belongs to the unknown team %s", document.Name, *document.TeamID)
		}
		route.TeamID = *document.TeamID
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
		targets = append(targets, Target{Model: model, Weight: target.Weight, Rules: work.readRules(route, target), endsAt: target.EndsAt})
	}
	return targets
}

func (work *preparation) readShadow(route RouteDocument) *Shadow {
	if route.Shadow == nil || work.switchedOff[route.Shadow.Model] {
		return nil
	}
	model := work.settings.models[route.Shadow.Model]
	if model == nil || model.Kind != Chat {
		work.refuse("route %s sends copies to %s, which is no model for chats", route.Name, route.Shadow.Model)
		return nil
	}
	return &Shadow{model: model, percent: route.Shadow.Percent, endsAt: route.Shadow.EndsAt}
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

func (work *preparation) addAccess(everyone []NameDocument, lists []AccessDocument) {
	forAll := work.newAccess()
	for _, name := range everyone {
		work.sortIn(forAll, name, Permit{isAllowed: true})
	}
	for _, list := range lists {
		access := work.newAccess()
		for _, thing := range list.Things {
			work.sortIn(access, thing.NameDocument, Permit{isAllowed: thing.IsAllowed, endsAt: thing.EndsAt})
		}
		access.everyone, access.toolsOfAll, access.promptsOfAll = forAll.own, forAll.ownTools, forAll.ownPrompts
		work.access[list.ID] = access
	}
}

func (work *preparation) newAccess() *Access {
	return &Access{own: map[string]Permit{}, ownTools: map[string]Permit{}, ownPrompts: map[string]Permit{}}
}

func (work *preparation) sortIn(access *Access, name NameDocument, permit Permit) {
	switch name.Kind {
	case kindTool, kindToolServer:
		access.ownTools[name.ID] = permit
	case kindPrompt:
		work.addPromptPermit(access.ownPrompts, name, permit)
	default:
		work.addPermit(access.own, name, permit)
	}
}

// addPermit connects a name with the model or route that it stands for.
func (work *preparation) addPermit(permits map[string]Permit, name NameDocument, permit Permit) {
	if work.switchedOff[name.ID] {
		return
	}
	permit.Model, permit.Route = work.models[name.ID], work.routes[name.ID]
	if permit.Model == nil && permit.Route == nil {
		work.refuse("an access list names the unknown %s %s", name.Kind, name.Name)
	}
	if _, isTaken := permits[name.Name]; isTaken {
		work.refuse("an access list has the name %s twice", name.Name)
	}
	permits[name.Name] = permit
}

func (work *preparation) addRoles(roles []RoleDocument) {
	for _, role := range roles {
		work.permissions[role.ID] = asSet(role.Permissions)
	}
}

func (work *preparation) addKeys(keys []KeyDocument) {
	for _, key := range keys {
		team := work.teams[key.TeamID]
		if team == nil {
			work.refuse("key %s belongs to the unknown team %s", key.ID, key.TeamID)
		}
		permissions, exists := work.permissions[key.RoleID]
		if !exists {
			work.refuse("key %s has the unknown role %s", key.ID, key.RoleID)
		}
		access := work.access[key.Access]
		if access == nil {
			// Also a copy from before there were access lists. Guessing could open something.
			work.refuse("key %s has the unknown access list %d", key.ID, key.Access)
		}
		work.settings.keys[key.Hash] = &Key{
			ID: &key.ID, CountsAs: key.ID, Team: team, OwnerKind: key.OwnerKind, ActorID: key.ActorID,
			Application: key.Application, Environment: key.Environment, ExpiresAt: key.ExpiresAt, PerMinute: key.RPMLimit,
			LeastLevel: work.readLeastLevel("key "+key.ID, key.DataLevel), KeepsTexts: keepsTexts(team, key.KeepsTexts),
			networks: key.Networks,
			Access:   access, uses: asSet(key.Uses), permissions: permissions,
		}
	}
}

func (work *preparation) addMembers(members []MemberDocument) {
	for _, member := range members {
		team := work.teams[member.TeamID]
		if team == nil {
			work.refuse("somebody is in the unknown team %s", member.TeamID)
		}
		permissions, exists := work.permissions[member.RoleID]
		if !exists {
			work.refuse("somebody in team %s has the unknown role %s", member.TeamID, member.RoleID)
		}
		access := work.access[member.Access]
		if access == nil {
			work.refuse("somebody in team %s has the unknown access list %d", member.TeamID, member.Access)
		}
		work.settings.members[membership{member.TeamID, member.PersonID}] = &Key{
			CountsAs: member.TeamID + "/" + member.PersonID, Team: team, OwnerKind: OwnedByPerson, ActorID: member.PersonID,
			Application: "playground", Environment: "development", PerMinute: member.RPMLimit, KeepsTexts: keepsTexts(team, true),
			Access: access, uses: map[string]bool{"models": true, "tools": true}, permissions: permissions,
		}
	}
}

// keepsTexts says whether a trace may have the text. Both the team and the application have to want it.
func keepsTexts(team *Team, application bool) bool {
	return team != nil && team.KeepsTexts && application // without a team the settings are refused anyway
}

// readLeastLevel returns nothing if nobody has chosen a level.
func (work *preparation) readLeastLevel(whose string, level *string) DataLevel {
	if level == nil {
		return ""
	}
	if !DataLevel(*level).IsKnown() {
		work.refuse("%s has the unknown data level %q", whose, *level)
	}
	return DataLevel(*level)
}

func (work *preparation) addAgents(agents []AgentDocument) {
	for _, agent := range agents {
		whose := "agent " + agent.Name
		team := work.teams[agent.TeamID]
		if team == nil {
			work.refuse("%s is in the unknown team %s", whose, agent.TeamID)
		}
		permissions, exists := work.permissions[agent.RoleID]
		if !exists {
			work.refuse("%s has the unknown role %s", whose, agent.RoleID)
		}
		access := work.access[agent.Access]
		if access == nil {
			work.refuse("%s has the unknown access list %d", whose, agent.Access)
		}
		work.settings.agents[agent.ID] = &Key{
			CountsAs: "agent/" + agent.ID, Team: team, OwnerKind: OwnedByAgent, ActorID: agent.ID,
			Application: agent.Name, Environment: "production", LeastLevel: work.readLeastLevel(whose, agent.DataLevel),
			KeepsTexts: keepsTexts(team, agent.KeepsTexts),
			Access:     access, uses: map[string]bool{"models": true, "tools": true}, permissions: permissions,
		}
	}
}

func (work *preparation) addPassKeys(keys []PassKeyDocument) {
	for _, key := range keys {
		if len(key.PublicKey) != ed25519.PublicKeySize {
			work.refuse("the pass key %s has %d bytes", key.ID, len(key.PublicKey)) // Go would panic at the first pass
		}
		work.settings.passKeys[key.ID] = &PassKey{public: key.PublicKey}
	}
}

// asSet makes "is it in the list?" one quick look. Go has no set; a map to true is the usual way.
func asSet(texts []string) map[string]bool {
	set := make(map[string]bool, len(texts))
	for _, text := range texts {
		set[text] = true
	}
	return set
}
