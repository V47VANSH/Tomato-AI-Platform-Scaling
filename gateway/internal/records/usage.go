// Package records has the shapes of what a gateway leaves behind for each request, as contracts/events describes them.
// The gateway writes them, and the ingester reads them.
package records

import "time"

// Usage is what a request used, and who pays. The ledger is made of these.
type Usage struct {
	Format       int       `json:"v"`
	RequestID    string    `json:"request_id"`
	TeamID       string    `json:"team_id"`
	KeyID        *string   `json:"api_key_id"` // nil: a pass from the console was used
	ModelID      string    `json:"model_id"`
	PriceID      string    `json:"price_id"`
	InputTokens  int       `json:"input_tokens"`
	CacheRead    int       `json:"cache_read_tokens,omitzero"`  // a part of InputTokens with a price of its own
	CacheWritten int       `json:"cache_write_tokens,omitzero"` // same
	OutputTokens int       `json:"output_tokens"`
	Cost         int64     `json:"cost_micro_inr"`
	IsEstimated  bool      `json:"is_estimated"` // the provider did not say, so we counted
	OccurredAt   time.Time `json:"occurred_at"`  // decides into which day and month it falls. Part of the ledger's key
}

// UsageFormat is the number in the field "v".
const UsageFormat = 1
