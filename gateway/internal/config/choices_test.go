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
		realKey:    "[{default tomato} {gemini-small gemini} {groq-large groq} {own-server own-server} {support-chat tomato}]",
		personsKey: "[{default tomato} {gemini-small gemini} {groq-large groq} {mock-a-ok mock-a} {test tomato}]",
	} {
		if got := fmt.Sprint(settings.ChoicesFor(settings.FindKey(key).Team)); got != expected {
			t.Errorf("got %s", got)
		}
	}
}

func TestTheProvidersBehindARoute(t *testing.T) {
	document := readExample(t)
	second := document.Models[0] // another model of the provider groq
	second.Name = "groq-second"
	document.Models = append(document.Models, second)
	document.Routes[0].Targets = append(document.Routes[0].Targets, TargetDocument{Model: "groq-second"})
	all, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	for route, expected := range map[string]string{
		"default":      "[groq gemini]", // each once
		"test":         "[mock-a]",
		"support-chat": "[]", // belongs to one team, so it is not a shared route
		"unknown":      "[]",
	} {
		if got := fmt.Sprint(all.ProvidersBehind(route)); got != expected {
			t.Errorf("%s: got %s", route, got)
		}
	}

	onlyGemini := func(name string) string { return map[string]string{"GEMINI_API_KEY": "a key"}[name] }
	withoutGroq, err := Prepare(document, Credentials{Getenv: onlyGemini, Box: ourBox()}, connect)
	if err != nil {
		t.Fatal(err)
	}
	if got := fmt.Sprint(withoutGroq.ProvidersBehind("default")); got != "[gemini]" {
		t.Errorf("groq has no key, but we got %s", got)
	}
}
