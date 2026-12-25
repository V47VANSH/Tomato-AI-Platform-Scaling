// Package config holds the settings that the control plane prepares: providers, models, routes, teams and keys.
//
// They are kept in memory, ready to be looked up, so a request never waits for a database (docs/decisions/0012).
package config

import (
	"encoding/json/v2"
	"fmt"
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
	Everyone  []NameDocument     `json:"everyone"` // what every caller may use
	Access    []AccessDocument   `json:"access"`
	Keys      []KeyDocument      `json:"keys"`
	Members   []MemberDocument   `json:"members"`
	PassKeys  []PassKeyDocument  `json:"pass_keys"`
}

type ProviderDocument struct {
	Name             string  `json:"name"`
	Format           string  `json:"format"` // how it wants to be asked: "openai_format" or "anthropic"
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
	Kind               string   `json:"kind"` // what it answers: "chat", "embedding", "rerank" or "moderation"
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
	Quality            *float64 `json:"quality"`
}

type RouteDocument struct {
	ID       string           `json:"id"`
	TeamID   *string          `json:"team_id"` // nil: shared by all teams
	Name     string           `json:"name"`
	Strategy string           `json:"strategy"`
	Targets  []TargetDocument `json:"targets"`
}

type TargetDocument struct {
	Model  string     `json:"model"`
	Weight int        `json:"weight"`
	EndsAt *time.Time `json:"ends_at"` // when the team of the route loses this model. nil: never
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
}

type BudgetDocument struct {
	Period      string `json:"period"`
	MicroRupees *int64 `json:"limit_micro_inr"` // nil: money is not limited. 0: nothing may be spent
	Tokens      *int64 `json:"limit_tokens"`    // the same for tokens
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
	ID          string     `json:"id"`
	Hash        string     `json:"hash"`
	TeamID      string     `json:"team_id"`
	RoleID      string     `json:"role_id"`
	OwnerKind   string     `json:"owner_kind"`
	ActorID     string     `json:"actor_id"`
	Application string     `json:"application"`
	Environment string     `json:"environment"`
	Uses        []string   `json:"uses"`
	RPMLimit    *int       `json:"rpm_limit"` // requests per minute. nil: no limit
	ExpiresAt   *time.Time `json:"expires_at"`
	Access      int        `json:"access"`
}

// MemberDocument is a person in a team. They need no API key if they come with a pass from the console.
type MemberDocument struct {
	TeamID   string `json:"team_id"`
	PersonID string `json:"person_id"`
	RoleID   string `json:"role_id"`
	RPMLimit *int   `json:"rpm_limit"` // as for a key
	Access   int    `json:"access"`
}

// PassKeyDocument checks who signed a pass. Everybody may know it: signing needs the other half, which only the control
// plane has.
type PassKeyDocument struct {
	ID        string `json:"id"`
	PublicKey []byte `json:"public_key"` // in base64
}

const knownFormat = 1

// AnthropicFormat is the one format of a provider that is not OpenAI's.
const AnthropicFormat = "anthropic"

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
