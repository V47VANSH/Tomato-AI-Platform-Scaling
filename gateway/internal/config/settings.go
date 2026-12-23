package config

import (
	"time"

	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/routing"
)

// Settings are ready for use: every name leads straight to what it means. They never change. A new version of the
// settings is a new value, so a request that began with one version also ends with it.
type Settings struct {
	Version string

	models       map[string]*Model
	sharedRoutes map[string]*Route
	keys         map[string]*Key // by the SHA-256 of the key
}

// Model is one model of one provider.
type Model struct {
	ID           string
	Name         string // what callers send
	UpstreamName string // what the provider calls it
	PriceID      string
	IsTest       bool // only test teams may use it
	Provider     providers.Provider
	Facts        routing.Candidate // what routing decides by
}

// Route is a list of models under one name, and the rule that orders them.
type Route struct {
	ID       string
	Name     string
	Strategy routing.Strategy
	Targets  []Target
}

// Target is one model of a route.
type Target struct {
	Model  *Model
	Weight int
}

// Team is who pays for a request.
type Team struct {
	ID           string
	IsTest       bool
	DefaultRoute *Route
	ownRoutes    map[string]*Route
}

// Key is what we know about an API key. The key itself is nowhere, only its hash.
type Key struct {
	ID          string
	Team        *Team
	OwnerKind   string
	ExpiresAt   *time.Time // nil: never
	uses        map[string]bool
	permissions map[string]bool
}

// OwnedByPerson is the OwnerKind of an employee's own key.
const OwnedByPerson = "person"

// FindKey returns nil if there is no such key.
func (settings *Settings) FindKey(hash string) *Key {
	return settings.keys[hash]
}

// FindModel returns nil if there is no such model.
func (settings *Settings) FindModel(name string) *Model {
	return settings.models[name]
}

// FindRoute looks at the team's own routes first, then at the shared ones. It returns nil if there is none. A route of
// another team is not found, as if it did not exist.
func (settings *Settings) FindRoute(team *Team, name string) *Route {
	if route := team.ownRoutes[name]; route != nil {
		return route
	}
	return settings.sharedRoutes[name]
}

// MayBeUsedFor says whether the key was made for this purpose, such as "models".
func (key *Key) MayBeUsedFor(use string) bool {
	return key.uses[use]
}

// Allows says whether the role of the key has this permission.
func (key *Key) Allows(permission string) bool {
	return key.permissions[permission]
}

// MayUse says whether a team may use a model at all. A real team never gets the answers of a pretend provider.
func (team *Team) MayUse(model *Model) bool {
	return !model.IsTest || team.IsTest
}
