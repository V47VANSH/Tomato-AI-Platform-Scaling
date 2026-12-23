package config

import (
	"fmt"
	"testing"
)

func TestTheChoicesOfATeam(t *testing.T) {
	document := readExample(t)
	document.Routes = append(document.Routes, RouteDocument{ID: "x", Name: "groq-large", Strategy: "cheapest", Targets: document.Routes[0].Targets})
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	for key, expected := range map[string]string{
		realKey:    "[{default tomato} {gemini-small gemini} {groq-large groq} {support-chat tomato}]",
		personsKey: "[{default tomato} {gemini-small gemini} {groq-large groq} {mock-a-ok mock-a} {test tomato}]",
	} {
		if got := fmt.Sprint(settings.ChoicesFor(settings.FindKey(key).Team)); got != expected {
			t.Errorf("got %s", got)
		}
	}
}
