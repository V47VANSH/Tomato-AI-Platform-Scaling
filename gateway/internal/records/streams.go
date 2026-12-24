package records

// The lines in Redis in which records wait for the ingester. An entry has one field, Field, with the record as JSON.
const (
	UsageStream = "tomato:stream:usage"  // never shortened. settle.lua writes it
	TraceStream = "tomato:stream:traces" // the oldest are dropped if it becomes too long
	Field       = "record"
)

// LedgerAddress is where the ingester takes usage from a gateway's journal: a JSON list of at most MostAtOnce records. It
// answers with 200 when the ledger has all of them.
const (
	LedgerAddress = "/internal/usage"
	MostAtOnce    = 500
)

// Added is that answer.
type Added struct {
	New int `json:"new"` // how many the ledger did not have
}
