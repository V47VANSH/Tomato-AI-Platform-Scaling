// Package config holds the settings that the control plane prepares: providers, models, routes, teams and keys.
//
// They are kept in memory, ready to be looked up, so a request never waits for a database (docs/decisions/0012).
package config

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"net/netip"
	"time"
)

// Document is the settings as they travel, exactly as contracts/settings.v1.schema.json describes them. Settings, in the
// next file, is the same prepared for use.
type Document struct {
	Format    int                `json:"v"`
	Version   string             `json:"version"`
	Providers []ProviderDocument `json:"providers"`
	Models    []ModelDocument    `json:"models"`
	Routes    []RouteDocument    `json:"routes"`
	Roles     []RoleDocument     `json:"roles"`
	Teams     []TeamDocument     `json:"teams"`

	ToolServers    []ToolServerDocument    `json:"tool_servers"` // this one and the next are in tools.go
	VirtualServers []VirtualServerDocument `json:"virtual_servers"`

	GuardrailGroups []GuardrailGroupDocument `json:"guardrail_groups"`
	Policies        []PolicyDocument         `json:"policies"` // only those that are switched on
	Limits          []LimitDocument          `json:"limits"`
	ToolRules       []ToolRuleDocument       `json:"tool_rules"`

	Everyone []NameDocument    `json:"everyone"` // what every caller may use
	Access   []AccessDocument  `json:"access"`
	Keys     []KeyDocument     `json:"keys"`
	Members  []MemberDocument  `json:"members"`
	Agents   []AgentDocument   `json:"agents"`
	Prompts  []PromptDocument  `json:"prompts"` // in prompts.go
	PassKeys []PassKeyDocument `json:"pass_keys"`
}

type ProviderDocument struct {
	Name             string  `json:"name"`
	Format           string  `json:"format"` // how it wants to be asked: "openai_format", "anthropic" or "web_service"
	BaseURL          string  `json:"base_url"`
	CredentialEnv    *string `json:"credential_env"`    // the name of a variable, never the key
	CredentialSealed *string `json:"credential_sealed"` // the key itself, encrypted. Both nil: needs no key
	HeadersSealed    *string `json:"headers_sealed"`    // more headers, as JSON and encrypted. nil: none
	DataLevel        string  `json:"data_level"`        // the most sensitive data that may be sent there
	IsTest           bool    `json:"is_test"`
	IsCustom         bool    `json:"is_custom"` // somebody typed in its address
}

type ModelDocument struct {
	ID                 string   `json:"id"`
	Name               string   `json:"name"`
	Kind               string   `json:"kind"` // what it answers: "chat", "embedding", "rerank", "moderation" or "service"
	Provider           string   `json:"provider"`
	UpstreamName       string   `json:"upstream_name"`
	SupportsTools      bool     `json:"supports_tools"`
	SupportsJSONSchema bool     `json:"supports_json_schema"`
	ContextWindow      int      `json:"context_window"`
	PriceID            string   `json:"price_id"`
	InputPrice         int64    `json:"input_price"`
	OutputPrice        int64    `json:"output_price"`
	CacheReadPrice     *int64   `json:"cache_read_price"` // nil in settings from before there was one
	CacheWritePrice    *int64   `json:"cache_write_price"`
	CallPrice          int64    `json:"call_price"` // of a web service. Models have none
	Quality            *float64 `json:"quality"`
}

type RouteDocument struct {
	ID       string           `json:"id"`
	TeamID   *string          `json:"team_id"` // nil: shared by all teams
	Name     string           `json:"name"`
	Strategy string           `json:"strategy"`
	Targets  []TargetDocument `json:"targets"`

	KeepsModelSeconds int `json:"keeps_model_s"` // how long a conversation stays with its model. 0: it does not
	SlowAfterMs       int `json:"slow_after_ms"` // a model whose first word takes longer goes to the end. 0: none does

	IsPersonal *bool `json:"is_personal"` // answers depend on who asks. nil in an old copy, and then the careful answer is yes

	Shadow *ShadowDocument `json:"shadow"` // nil: no model gets copies
}

// ShadowDocument names a model that gets copies of some requests.
type ShadowDocument struct {
	Model   string     `json:"model"`
	Percent int        `json:"percent"`
	EndsAt  *time.Time `json:"ends_at"`
}

type TargetDocument struct {
	Model  string     `json:"model"`
	Weight int        `json:"weight"`
	EndsAt *time.Time `json:"ends_at"` // when the team of the route loses this model. nil: never

	Rules *RulesDocument `json:"rules"` // nil: none
}

// RulesDocument is what a route says about one of its models. A field that is missing means "as usual".
type RulesDocument struct {
	Tries          int                 `json:"tries"`
	PauseMs        int                 `json:"pause_ms"`
	FirstWordMs    int                 `json:"first_word_ms"`
	GoOnAfter      []int               `json:"go_on_after"`
	IsNeverStandIn bool                `json:"is_never_stand_in"`
	Settings       ModelSettings       `json:"settings"`
	Headers        map[string]string   `json:"headers"`
	OnlyFor        []ConditionDocument `json:"only_for"`
}

// ModelSettings take the place of what the caller wrote, under the names of OpenAI's format.
type ModelSettings struct {
	Temperature *float64                  `json:"temperature,omitzero"`
	MaxTokens   *int                      `json:"max_tokens,omitzero"`
	Others      map[string]jsontext.Value `json:",embed"`
}

type ConditionDocument struct {
	About  string   `json:"about"` // "application", "environment" or "label". For policies also "person", "model" and "route"
	Label  string   `json:"label"`
	Values []string `json:"values"`
}

type RoleDocument struct {
	ID          string   `json:"id"`
	Permissions []string `json:"permissions"`
}

type TeamDocument struct {
	ID             string `json:"id"`
	DefaultRouteID string `json:"default_route_id"`
	IsTest         bool   `json:"is_test"`

	Budgets       []BudgetDocument `json:"budgets"`
	PIIMode       string           `json:"pii_mode"`
	BlockedTopics []string         `json:"blocked_topics"`
	SchemaRepair  bool             `json:"schema_repair"`
	KeepsTexts    bool             `json:"keeps_texts"` // missing in an old copy: no. The careful answer is the right guess

	Cache *CacheDocument `json:"cache"` // nil: it is off
}

// CacheDocument says when a team gets an answer that somebody else in it has got before.
type CacheDocument struct {
	Similarity float64 `json:"similarity"`
	Seconds    int     `json:"seconds"`
}

type BudgetDocument struct {
	Period      string `json:"period"`
	MicroRupees *int64 `json:"limit_micro_inr"` // nil: money is not limited. 0: nothing may be spent
	Tokens      *int64 `json:"limit_tokens"`    // the same for tokens
}

// GuardrailGroupDocument is a list of checks under one name.
type GuardrailGroupDocument struct {
	ID     string          `json:"id"`
	Name   string          `json:"name"`
	Checks []CheckDocument `json:"checks"`
}

// CheckDocument is one check. Which fields count depends on its kind.
type CheckDocument struct {
	Kind      string   `json:"kind"`
	WhenFound string   `json:"when_found"`  // "refuse", "hide" or "note"
	IfItFails string   `json:"if_it_fails"` // "refuse" or "pass"
	List      []string `json:"values"`
	Patterns  []string `json:"patterns"`
	Longest   int      `json:"longest"`
	ModelID   string   `json:"model_id,omitzero"` // whom to ask, for "harmful" and "web"
}

// PolicyDocument says when a group runs, and for whom.
type PolicyDocument struct {
	ID          string              `json:"id"`
	Name        string              `json:"name"`
	GroupID     string              `json:"group_id"`
	IsCompanys  bool                `json:"is_companys"`
	IsForAll    bool                `json:"is_for_all"` // all teams, also those that come later
	TeamIDs     []string            `json:"team_ids"`   // if it is not for all
	Places      []string            `json:"places"`     // "question", "answer", "before_tool", "after_tool" or "passage"
	OnlyWatches bool                `json:"only_watches"`
	OnlyFor     []ConditionDocument `json:"only_for"`
	Except      []ConditionDocument `json:"except"`
	Message     string              `json:"message"`
}

// LimitDocument is one more line that a request must not cross.
type LimitDocument struct {
	ID          string              `json:"id"`
	Name        string              `json:"name"`
	IsCompanys  bool                `json:"is_companys"`
	IsForAll    bool                `json:"is_for_all"`
	TeamIDs     []string            `json:"team_ids"`
	ForEach     string              `json:"for_each"` // "together", "team", "person", "application", "model" or "provider"
	Period      string              `json:"period"`
	MicroRupees *int64              `json:"limit_micro_inr"` // nil: money is not limited
	Tokens      *int64              `json:"limit_tokens"`
	Requests    *int64              `json:"limit_requests"`
	OnlyWarns   bool                `json:"only_warns"`
	OnlyFor     []ConditionDocument `json:"only_for"`
	Except      []ConditionDocument `json:"except"`
}

// NameDocument says what a name in a request means.
type NameDocument struct {
	Kind string `json:"kind"` // "model" or "route"
	ID   string `json:"id"`
	Name string `json:"name"` // what the caller writes. A route of another team begins with that team's name
}

// AccessDocument is what a caller has besides, or instead of, what everyone has. Many callers have the same, so keys and
// members name one of these.
type AccessDocument struct {
	ID     int             `json:"id"`
	Things []ThingDocument `json:"things"`
}

type ThingDocument struct {
	NameDocument
	IsAllowed bool       `json:"is_allowed"` // false: their team knows it, but they may not use it
	EndsAt    *time.Time `json:"ends_at"`
}

type KeyDocument struct {
	ID          string         `json:"id"`
	Hash        string         `json:"hash"`
	TeamID      string         `json:"team_id"`
	RoleID      string         `json:"role_id"`
	OwnerKind   string         `json:"owner_kind"`
	ActorID     string         `json:"actor_id"`
	Application string         `json:"application"`
	Environment string         `json:"environment"`
	Uses        []string       `json:"uses"`
	RPMLimit    *int           `json:"rpm_limit"` // requests per minute. nil: no limit
	ExpiresAt   *time.Time     `json:"expires_at"`
	Access      int            `json:"access"`
	DataLevel   *string        `json:"data_level"` // the least level of its application's requests. nil: none was chosen
	KeepsTexts  bool           `json:"keeps_texts"`
	Networks    []netip.Prefix `json:"networks"` // it works only from there. Empty: from everywhere
}

// MemberDocument is a person in a team. They need no API key if they come with a pass from the console.
type MemberDocument struct {
	TeamID   string `json:"team_id"`
	PersonID string `json:"person_id"`
	RoleID   string `json:"role_id"`
	RPMLimit *int   `json:"rpm_limit"` // as for a key
	Access   int    `json:"access"`
}

// AgentDocument is an agent that we run ourselves. It has no key: our agent runtime comes with a pass that names it.
type AgentDocument struct {
	ID         string  `json:"id"` // also that of its application
	TeamID     string  `json:"team_id"`
	RoleID     string  `json:"role_id"`
	Name       string  `json:"name"`
	Access     int     `json:"access"`
	DataLevel  *string `json:"data_level"` // as for a key
	KeepsTexts bool    `json:"keeps_texts"`
}

// PassKeyDocument checks who signed a pass. Everybody may know it: signing needs the other half, which only the control
// plane has.
type PassKeyDocument struct {
	ID        string `json:"id"`
	PublicKey []byte `json:"public_key"` // in base64
}

const knownFormat = 1

// The formats of accounts that are not OpenAI's.
const (
	AnthropicFormat = "anthropic"
	WebService      = "web_service" // no model at all, and in no format that we know
)

// ReadDocument reads the settings from JSON. A field we do not know is ignored, so that the control plane can be updated
// before the gateways.
func ReadDocument(text []byte) (Document, error) {
	var document Document
	if err := json.Unmarshal(text, &document); err != nil {
		return Document{}, fmt.Errorf("the settings are not readable: %w", err)
	}
	if document.Format != knownFormat {
		return Document{}, fmt.Errorf("the settings have format %d, and we only know %d", document.Format, knownFormat)
	}
	if document.Version == "" {
		return Document{}, fmt.Errorf("the settings have no version")
	}
	return document, nil
}
