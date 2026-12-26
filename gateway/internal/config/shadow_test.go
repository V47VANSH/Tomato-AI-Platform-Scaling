package config

import (
	"strings"
	"testing"
	"time"
)

// Record 0069: a route can send copies of its requests to one more model.
func TestTheShadowOfARoute(t *testing.T) {
	for _, test := range []struct {
		name     string
		shadow   ShadowDocument
		team     string // the key of a team
		expected string
	}{
		{"a real team tries a model", ShadowDocument{Model: "gemini-small", Percent: 7}, realKey, "gemini-small"},
		{"until the end of its access", ShadowDocument{Model: "gemini-small", Percent: 7, EndsAt: new(today.Add(time.Second))}, realKey, "gemini-small"},
		{"and not after it", ShadowDocument{Model: "gemini-small", Percent: 7, EndsAt: &today}, realKey, ""},
		{"a test team may try a pretended model", ShadowDocument{Model: "mock-a-ok", Percent: 7}, personsKey, "mock-a-ok"},
		{"a real team may not", ShadowDocument{Model: "mock-a-ok", Percent: 7}, realKey, ""},
	} {
		t.Run(test.name, func(t *testing.T) {
			document := readExample(t)
			document.Routes[0].Shadow = &test.shadow
			settings, err := prepareWithAllKeys(document)
			if err != nil {
				t.Fatal(err)
			}
			model, percent := settings.sharedRoutes["default"].ShadowFor(settings.FindKey(test.team).Team, today)
			if test.expected == "" {
				if model != nil || percent != 0 {
					t.Errorf("%s gets %d of 100", model.Name, percent)
				}
				return
			}
			if model == nil || model.Name != test.expected || percent != 7 {
				t.Errorf("got %v and %d", model, percent)
			}
		})
	}
}

func TestARouteWithoutAShadowSendsNoCopies(t *testing.T) {
	settings := prepareExample(t)
	if model, _ := (&Route{}).ShadowFor(settings.FindKey(realKey).Team, today); model != nil {
		t.Errorf("%s gets copies", model.Name)
	}
}

func TestAShadowThatCannotAnswerChatsIsRefused(t *testing.T) {
	for name, change := range map[string]func(*Document){
		"unknown": func(document *Document) { document.Routes[0].Shadow = &ShadowDocument{Model: "nothing", Percent: 7} },
		"no chat model": func(document *Document) {
			document.Models[1].Kind = string(Embedding)
			document.Routes[0].Shadow = &ShadowDocument{Model: document.Models[1].Name, Percent: 7}
		},
	} {
		t.Run(name, func(t *testing.T) {
			document := readExample(t)
			change(&document)
			if _, err := prepareWithAllKeys(document); err == nil || !strings.Contains(err.Error(), "which is no model for chats") {
				t.Errorf("the reason is %v", err)
			}
		})
	}
}
