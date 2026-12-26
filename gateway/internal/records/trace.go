package records

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"regexp"
	"time"
)

// Trace is what happened to one request. It explains; the money comes only from Usage. No text in it has personal data.
type Trace struct {
	Format    int     `json:"v"`
	RequestID string  `json:"request_id"`
	SessionID *string `json:"session_id,omitzero"`

	ParentRequestID *string `json:"parent_request_id,omitzero"` // of a copy: the live request that it is from

	TeamID      string  `json:"team_id"`
	KeyID       *string `json:"api_key_id"` // nil: a pass from the console was used
	ActorKind   string  `json:"actor_kind"` // person, application, agent or service
	ActorID     string  `json:"actor_id"`
	OnBehalfOf  *string `json:"on_behalf_of,omitzero"` // the person for whom an agent worked
	AgentID     *string `json:"agent_id,omitzero"`
	Application string  `json:"application"`
	Environment string  `json:"environment"`
	Kind        string  `json:"kind"`

	Route          string  `json:"route"`
	Strategy       string  `json:"strategy"`
	RequestedModel string  `json:"requested_model"`
	ServedProvider *string `json:"served_provider"` // both nil: nobody answered
	ServedModel    *string `json:"served_model"`

	PromptVersionID *string `json:"prompt_version_id,omitzero"` // the saved prompt that it used

	DataLevel string            `json:"data_level"`
	Labels    map[string]string `json:"labels"` // what the caller said about the request

	StatusCode    int       `json:"status_code"`
	ErrorCode     *string   `json:"error_code,omitzero"` // can be there with status 200: a stream that broke off
	IsStream      bool      `json:"is_stream"`
	CacheResult   string    `json:"cache_result"`
	FallbackCount int       `json:"fallback_count"`
	Attempts      []Attempt `json:"attempts"`
	Guardrails    []Finding `json:"guardrail_actions"`

	InputTokens  int   `json:"input_tokens"`
	OutputTokens int   `json:"output_tokens"`
	Cost         int64 `json:"cost_micro_inr"`

	OverheadMs   float64  `json:"overhead_ms"` // our own part of the time
	FirstTokenMs *float64 `json:"first_token_ms,omitzero"`
	TotalMs      float64  `json:"total_ms"`

	Request   jsontext.Value `json:"request_redacted"`
	Response  jsontext.Value `json:"response_redacted,omitzero"`
	StartedAt time.Time      `json:"started_at"` // part of the key in the database
}

// Attempt is one provider that was tried, or passed over.
type Attempt struct {
	Number     int    `json:"attempt_no"` // from 1
	Provider   string `json:"provider"`
	Model      string `json:"model"`
	Outcome    string `json:"outcome"`
	StatusCode *int   `json:"status_code"`
	Breaker    string `json:"breaker_state"` // when the attempt began
	IsChaos    bool   `json:"is_chaos"`      // the caller asked for this failure
	LatencyMs  int64  `json:"latency_ms"`
}

// Finding is how often a guardrail did something, and never with what.
type Finding struct {
	Kind  string `json:"kind"`
	Count int    `json:"count"`

	// Only if a policy of the company or of the team was the reason.
	PolicyID string `json:"policy_id,omitzero"`
	Policy   string `json:"policy,omitzero"` // its name at that time
	Place    string `json:"place,omitzero"`  // where in the request or the answer
	Action   string `json:"action,omitzero"` // "refused", "hidden", "noted" or "failed"
}

// Line returns the trace as JSON that the database accepts.
func (trace Trace) Line() ([]byte, error) {
	text, err := json.Marshal(trace, jsontext.AllowInvalidUTF8(true)) // wrong letters become a question mark
	if err != nil {
		return nil, err
	}
	return escapes.ReplaceAllFunc(text, func(escape []byte) []byte {
		if string(escape) == `\u0000` {
			return []byte(`\ufffd`)
		}
		return escape
	}), nil
}

// escapes finds the letter with the number 0, which JSON allows and Postgres refuses: \u0000. It also finds each pair \\
// to jump over it, because in \\u0000 the second sign belongs to the first one: there, somebody wrote about this letter.
var escapes = regexp.MustCompile(`\\\\|\\u0000`)

// TraceFormat is the number in the field "v".
const TraceFormat = 1
