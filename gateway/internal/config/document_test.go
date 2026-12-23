package config

import (
	"encoding/json/v2"
	"os"
	"reflect"
	"strings"
	"testing"
)

// If a field of the contract had no place in Document, it would be missing when the document is written again.
func TestTheDocumentHoldsEverythingInTheContract(t *testing.T) {
	text, err := os.ReadFile("../../../contracts/settings.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	written, err := json.Marshal(readExample(t))
	if err != nil {
		t.Fatal(err)
	}

	var original, again any
	if json.Unmarshal(text, &original) != nil || json.Unmarshal(written, &again) != nil {
		t.Fatal("one of the two is not JSON")
	}
	if !reflect.DeepEqual(original, again) {
		t.Errorf("something got lost:\n%s", written)
	}
}

func TestDocumentsThatAreRefused(t *testing.T) {
	cases := []struct{ name, text, reason string }{
		{"no JSON", `{"v": 1`, "not readable"},
		{"wrong type", `{"v": 1, "version": "a", "keys": 5}`, "not readable"},
		{"another format", `{"v": 2, "version": "a"}`, "format 2"},
		{"no format", `{"version": "a"}`, "format 0"},
		{"no version", `{"v": 1}`, "no version"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			_, err := ReadDocument([]byte(testCase.text))
			if err == nil || !strings.Contains(err.Error(), testCase.reason) {
				t.Errorf("got %v", err)
			}
		})
	}
}

func TestAnUnknownFieldIsIgnored(t *testing.T) {
	document, err := ReadDocument([]byte(`{"v": 1, "version": "a", "invented_later": {"x": 1}}`))
	if err != nil || document.Version != "a" {
		t.Errorf("got %v and %v", document, err)
	}
}
