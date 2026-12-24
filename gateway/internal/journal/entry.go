package journal

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
)

// Event says what happened to a request.
type Event string

// The two events of each request. One that was reserved and never settled belongs to a gateway that crashed: then the
// estimate is what the ledger gets.
const (
	Reserved Event = "reserved"
	Settled  Event = "settled"
)

// Entry is one line of the journal.
type Entry struct {
	Event   Event  `json:"event"`
	Request string `json:"request_id"`

	// Usage is the record for the ledger. With "reserved" it is the estimate. It is missing if the request cost nothing.
	Usage jsontext.Value `json:"usage,omitzero"`
}

func (entry Entry) line() ([]byte, error) {
	text, err := json.Marshal(entry)
	if err != nil {
		return nil, err
	}
	return append(text, '\n'), nil
}
