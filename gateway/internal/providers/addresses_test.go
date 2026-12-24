package providers

import (
	"encoding/json/v2"
	"net/netip"
	"os"
	"testing"
)

// examples is contracts/custom-model-addresses.json. The control plane is tested with the same ones.
type examples struct {
	Public  []string `json:"public"`
	Private []string `json:"private"` // only with the switch for development
	Never   []string `json:"never"`
}

func readExamples(t *testing.T) examples {
	t.Helper()
	text, err := os.ReadFile("../../../contracts/custom-model-addresses.json")
	if err != nil {
		t.Fatal(err)
	}
	var found examples
	if err := json.Unmarshal(text, &found); err != nil {
		t.Fatal(err)
	}
	if len(found.Public) < 10 || len(found.Private) < 10 || len(found.Never) < 10 {
		t.Fatalf("there are only %d, %d and %d examples", len(found.Public), len(found.Private), len(found.Never))
	}
	return found
}

func TestWhereACustomModelMayBe(t *testing.T) {
	found := readExamples(t)
	for _, group := range []struct {
		addresses           []string
		usually, withSwitch bool
	}{
		{found.Public, true, true},
		{found.Private, false, true},
		{found.Never, false, false},
	} {
		for _, text := range group.addresses {
			address := netip.MustParseAddr(text)
			if mayConnect(address, false) != group.usually || mayConnect(address, true) != group.withSwitch {
				t.Errorf("%s: got %v, and %v with the switch", text, mayConnect(address, false), mayConnect(address, true))
			}
		}
	}
}
