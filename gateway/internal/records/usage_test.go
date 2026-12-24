package records

import (
	"encoding/json/v2"
	"os"
	"testing"
	"time"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

func TestAUsageRecordFollowsTheContract(t *testing.T) {
	const id = "01890a5d-ac96-774b-bcce-b302099a8057"
	key := id
	expectContract(t, "usage.v1.schema.json", map[string]any{
		"with a key":                Usage{Format: UsageFormat, RequestID: id, TeamID: id, KeyID: &key, ModelID: id, PriceID: id, InputTokens: 1, OutputTokens: 2, Cost: 3, OccurredAt: time.Now()},
		"from the console, nothing": Usage{Format: UsageFormat, RequestID: id, TeamID: id, ModelID: id, PriceID: id, IsEstimated: true, OccurredAt: time.Now().UTC()},
	})
}

// expectContract holds records against a file in contracts/events. The gateway and the ingester could both be changed in
// the same wrong way, and would still understand each other.
func expectContract(t *testing.T, name string, examples map[string]any) {
	t.Helper()
	file, err := os.Open("../../../contracts/events/" + name)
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
	if err := compiler.AddResource("contract.json", contract); err != nil {
		t.Fatal(err)
	}
	schema := compiler.MustCompile("contract.json")

	for example, record := range examples {
		text, err := json.Marshal(record)
		if err != nil {
			t.Fatal(err)
		}
		var value any
		if err := json.Unmarshal(text, &value); err != nil {
			t.Fatal(err)
		}
		if err := schema.Validate(value); err != nil {
			t.Errorf("%s: %v", example, err)
		}
	}
}
