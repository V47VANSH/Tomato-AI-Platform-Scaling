package records

import (
	"encoding/json/v2"
	"os"
	"testing"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

// The gateway and the ingester could both be changed in the same wrong way, and would still understand each other. So the
// shape is held against the contract.
func TestARecordFollowsTheContract(t *testing.T) {
	file, err := os.Open("../../../contracts/events/usage.v1.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	contract, err := jsonschema.UnmarshalJSON(file)
	if err != nil {
		t.Fatal(err)
	}
	compiler := jsonschema.NewCompiler()
	compiler.AssertFormat() // an id must really be a UUID
	if err := compiler.AddResource("usage.json", contract); err != nil {
		t.Fatal(err)
	}
	schema := compiler.MustCompile("usage.json")

	const id = "01890a5d-ac96-774b-bcce-b302099a8057"
	key := id
	for name, record := range map[string]Usage{
		"with a key":                {Format: UsageFormat, RequestID: id, TeamID: id, KeyID: &key, ModelID: id, PriceID: id, InputTokens: 1, OutputTokens: 2, Cost: 3, OccurredAt: time.Now()},
		"from the console, nothing": {Format: UsageFormat, RequestID: id, TeamID: id, ModelID: id, PriceID: id, IsEstimated: true, OccurredAt: time.Now().UTC()},
	} {
		text, err := json.Marshal(record)
		if err != nil {
			t.Fatal(err)
		}
		var value any
		if err := json.Unmarshal(text, &value); err != nil {
			t.Fatal(err)
		}
		if err := schema.Validate(value); err != nil {
			t.Errorf("%s: %v", name, err)
		}
	}
}
