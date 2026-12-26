package config

import (
	"crypto/ed25519"
	"net/netip"
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/cache"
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
	members      map[membership]*Key
	agents       map[string]*Key // by their id
	passKeys     map[string]*PassKey
	toolDoors    map[string]*ToolDoor
}

// membership is a person in a team. The same person can be in several, with another role in each.
type membership struct{ team, person string }

// Model is one model of one provider.
type Model struct {
	ID           string
	Name         string // what callers send
	Kind         ModelKind
	UpstreamName string // what the provider calls it
	PriceID      string
	DataLevel    DataLevel // the most sensitive data that may be sent there
	IsTest       bool      // only test teams may use it
	Provider     providers.Provider
	Facts        routing.Candidate // what routing decides by

	// What a million tokens cost that the provider still knows from an earlier question, or writes down for a later one.
	CacheReadPrice, CacheWritePrice int64

	CallPrice int64 // what one call of a web service costs, in micro-rupees
}

// ModelKind is what a model answers. Each kind has its own address, because the questions look different.
type ModelKind string

// The kinds.
const (
	Chat       ModelKind = "chat"
	Embedding  ModelKind = "embedding" // turns a text into numbers, so that texts can be compared
	Rerank     ModelKind = "rerank"    // says which of several texts fit a question best
	Moderation ModelKind = "moderation"
	Service    ModelKind = "service" // a web service that is no model
)

// Route is a list of models under one name, and the rule that orders them.
type Route struct {
	ID           string
	TeamID       string // the team that made it. Empty: it belongs to all
	Name         string
	StrategyName string
	Strategy     routing.Strategy
	Targets      []Target

	KeepsModelFor time.Duration // a conversation stays this long with the model that answered. 0: it does not
	SlowAfter     time.Duration // a model whose first word takes longer goes to the end. 0: none does
	IsPersonal    bool          // its answers depend on who asks, so nobody else may get them
	shadow        *Shadow       // nil: there is none
}

// Target is one model of a route.
type Target struct {
	Model  *Model
	Weight int
	Rules  Rules
	endsAt *time.Time // when the team of the route loses this model. nil: never
}

// Shadow is a model that gets copies of the requests of a route, to compare it with the others (docs/decisions/0069).
type Shadow struct {
	model   *Model
	percent int        // of the requests
	endsAt  *time.Time // when the team of the route loses this model. nil: never
}

// ShadowFor returns the shadow, if this team may use it now.
func (route *Route) ShadowFor(team *Team, now time.Time) (model *Model, percent int) {
	shadow := route.shadow
	if shadow == nil || isOver(shadow.endsAt, now) || (shadow.model.IsTest && !team.IsTest) {
		return nil, 0
	}
	return shadow.model, shadow.percent
}

// Team is who pays for a request.
type Team struct {
	ID           string
	IsTest       bool
	DefaultRoute *Route

	Budgets       []Budget // a request must fit into all of them. None: nothing is limited
	PersonalData  PersonalDataMode
	BlockedTopics []string
	Limits        []*Limit  // more of the same, finer: for each person, for one model, and the company's
	Policies      []*Policy // checks that go beyond these simple ones
	toolRules     []*ToolRule
	ToolsSayUpTo  DataLevel     // the most sensitive that any tool of the company can say
	KeepsTexts    bool          // whether traces may have the text of questions and answers
	Cache         *cache.Policy // nil: it is off
	RepairsSchema bool          // ask once more when an answer breaks the caller's JSON schema
}

// Budget is what a team may use in one period.
type Budget struct {
	Period      Period
	MicroRupees *int64 // nil: money is not limited. 0: nothing may be spent
	Tokens      *int64 // the same for tokens of questions and answers together
	Requests    *int64 // the same for requests. Only a Limit has it
}

// Period is how long a budget lasts until it begins anew.
type Period string

// The periods. PerTeam never begins anew.
const (
	PerMinute  Period = "minute"
	PerHour    Period = "hour"
	PerDay     Period = "day"
	PerWeek    Period = "week"
	PerMonth   Period = "month"
	PerQuarter Period = "quarter"
	PerTeam    Period = "total"
)

// The budget of a team only has a day, a month and everything.
var knownPeriods = []Period{PerMinute, PerHour, PerDay, PerWeek, PerMonth, PerQuarter, PerTeam}

// PersonalDataMode is what happens to a request with a phone number in it. There is no "off".
type PersonalDataMode string

// The modes.
const (
	HidePersonalData   PersonalDataMode = "redact" // the provider sees [PHONE_1] instead
	RefusePersonalData PersonalDataMode = "block"
)

// Key is what we know about an API key. The key itself is nowhere, only its hash. It also stands for a person who comes
// with a pass from the console and has no key.
type Key struct {
	ID          *string // nil: a pass from the console
	CountsAs    string  // under this name its requests are counted: the id, or the team and the person of a pass
	Team        *Team
	OwnerKind   string
	ActorID     string // the person or the agent, or the key itself if a program uses it
	OnBehalfOf  *Key   // the person for whom an agent works. nil: it works for nobody in particular
	Application string // this and the next one say in a trace what the key is for
	Environment string
	ExpiresAt   *time.Time     // nil: never
	PerMinute   *int           // requests in any 60 seconds. nil: no limit
	LeastLevel  DataLevel      // its requests are at least so sensitive. Empty: nobody has chosen
	KeepsTexts  bool           // as its team says, and its application too
	networks    []netip.Prefix // see WorksFrom
	Access      *Access        // which models and routes they may use
	uses        map[string]bool
	permissions map[string]bool
}

// WorksFrom says whether a call from this address may use the key.
func (key *Key) WorksFrom(address netip.Addr) bool {
	return len(key.networks) == 0 || slices.ContainsFunc(key.networks, func(network netip.Prefix) bool { return network.Contains(address) })
}

// Whose a key can be. The ones for people and agents are also for a pass.
const (
	OwnedByPerson      = "person"
	OwnedByApplication = "application"
	OwnedByAgent       = "agent"
)

// PassKey checks who signed a pass.
type PassKey struct{ public ed25519.PublicKey }

// HasSigned says whether the owner of the other half has signed exactly this content.
func (key *PassKey) HasSigned(content, signature []byte) bool {
	return ed25519.Verify(key.public, content, signature)
}

// FindKey returns nil if there is no such key.
func (settings *Settings) FindKey(hash string) *Key {
	return settings.keys[hash]
}

// FindMember returns what this person may do in this team, or nil if they are not in it.
func (settings *Settings) FindMember(team, person string) *Key {
	return settings.members[membership{team, person}]
}

// FindAgent returns what this agent may do, or nil if there is none or it is switched off.
func (settings *Settings) FindAgent(id string) *Key {
	return settings.agents[id]
}

// FindPassKey returns nil if there is no such key.
func (settings *Settings) FindPassKey(id string) *PassKey {
	return settings.passKeys[id]
}

// FindModel returns nil if there is no such model. It does not ask who may use it.
func (settings *Settings) FindModel(name string) *Model {
	return settings.models[name]
}

// WorkingFor returns the same key of an agent, for one person. It then gets only tools that the person may use too.
func (key *Key) WorkingFor(person *Key) *Key {
	forPerson := *key
	forPerson.OnBehalfOf = person
	return &forPerson
}

// Person returns the id of the person who is asking, also through an agent. Empty: it is a program.
func (key *Key) Person() string {
	if key.OnBehalfOf != nil {
		return key.OnBehalfOf.ActorID
	}
	if key.OwnerKind == OwnedByPerson {
		return key.ActorID
	}
	return ""
}

// MayBeUsedFor says whether the key was made for this purpose, such as "models".
func (key *Key) MayBeUsedFor(use string) bool {
	return key.uses[use]
}

// Allows says whether the role of the key has this permission.
func (key *Key) Allows(permission string) bool {
	return key.permissions[permission]
}

// TargetsFor returns the models of a route that a team may get now. It is a second lock behind the access lists: a real
// team never gets the answers of a pretend provider.
func (route *Route) TargetsFor(team *Team, now time.Time) []Target {
	var usable []Target
	for _, target := range route.Targets {
		if (!target.Model.IsTest || team.IsTest) && !isOver(target.endsAt, now) {
			usable = append(usable, target)
		}
	}
	return usable
}
