package config

import (
	"fmt"
	"testing"
	"time"
)

var today = time.Date(2026, 12, 25, 12, 0, 0, 0, time.UTC)

const asha = "01900000-0000-7000-8000-000000000701" // she is in both teams of the example

func TestWhatACallerMayUse(t *testing.T) {
	settings := prepareExample(t)
	application, member := settings.FindKey(realKey), settings.FindMember(realTeam, asha)

	for name, expected := range map[string][2]string{ // of the application, and of asha in the same team
		"gemini-small": {"allowed", "allowed"},
		"groq-large":   {"allowed", "refused"},
		"support-chat": {"allowed", "refused"},
		"default":      {"allowed", "allowed"},
		"mock-a-ok":    {"unknown", "unknown"}, // only the test team knows it
		"auto":         {"unknown", "unknown"},
	} {
		got := [2]string{describePermit(application, name, today), describePermit(member, name, today)}
		if got != expected {
			t.Errorf("%s: got %v, expected %v", name, got, expected)
		}
	}
}

func describePermit(key *Key, name string, now time.Time) string {
	switch permit, isKnown := key.Access.Find(name); {
	case !isKnown:
		return "unknown"
	case permit.IsValid(now):
		return "allowed"
	default:
		return "refused"
	}
}

func TestAccessEndsToTheSecond(t *testing.T) {
	member := prepareExample(t).FindMember(realTeam, asha)
	end := time.Date(2099, 1, 1, 0, 0, 0, 0, time.UTC) // as in the example
	if got := describePermit(member, "gemini-small", end.Add(-time.Second)); got != "allowed" {
		t.Errorf("a second before: %s", got)
	}
	if got := describePermit(member, "gemini-small", end); got != "refused" {
		t.Errorf("at the end: %s", got)
	}
}

func TestARouteIsFoundUnderItsNameForThisCaller(t *testing.T) {
	document := readExample(t)
	owned := document.Routes[2] // "support-chat" of the first team, now also given to the second one
	document.Access[1].Things = append(document.Access[1].Things, ThingDocument{NameDocument{"route", owned.ID, "orders/support-chat"}, true, nil})
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	owner, other := settings.FindKey(realKey), settings.FindKey(personsKey)
	first, _ := owner.Access.Find("support-chat")
	second, _ := other.Access.Find("orders/support-chat")
	if first.Route == nil || first.Route != second.Route || names(first.Route) != "gemini-small groq-large" {
		t.Errorf("got %+v and %+v", first.Route, second.Route)
	}
	if describePermit(other, "support-chat", today) != "unknown" {
		t.Error("the other team can use the name of the owner")
	}
	if !owner.Access.MayUse(first.Route, today) || settings.FindMember(realTeam, asha).Access.MayUse(first.Route, today) {
		t.Error("the same question about the route itself has another answer")
	}
}

// The control plane never writes such lists. If it does by mistake, this is the second lock.
func TestARouteGivesNoTeamWhatOnlyAnotherMayHave(t *testing.T) {
	document := readExample(t)
	document.Routes[0].Targets = []TargetDocument{{Model: "mock-a-ok"}, {Model: "own-server"}, {Model: "groq-large", EndsAt: &today}, {Model: "gemini-small"}}
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	route := settings.sharedRoutes["default"]
	for key, expected := range map[string]string{
		realKey:    "own-server gemini-small", // it prepares its own server. No pretended answers
		personsKey: "mock-a-ok gemini-small",  // a test team
	} {
		if got := names(&Route{Targets: route.TargetsFor(settings.FindKey(key).Team, today)}); got != expected {
			t.Errorf("got %s, expected %s", got, expected)
		}
	}
	if got := len(route.TargetsFor(settings.FindKey(realKey).Team, today.Add(-time.Second))); got != 3 {
		t.Errorf("a second before the end there are %d models", got)
	}
}

func TestTheChoicesOfACaller(t *testing.T) {
	settings := prepareExample(t)
	for expected, key := range map[string]*Key{
		"[{default tomato} {gemini-small gemini} {groq-large groq} {own-server own-server} {support-chat tomato}]": settings.FindKey(realKey),
		"[{default tomato} {gemini-small gemini} {groq-large groq} {mock-a-ok mock-a} {test tomato}]":              settings.FindKey(personsKey),
		"[{default tomato} {gemini-small gemini}]":                                                                 settings.FindMember(realTeam, asha),
	} {
		if got := fmt.Sprint(key.Choices(today)); got != expected {
			t.Errorf("got %s", got)
		}
	}

	settings.FindKey(realKey).Team.DefaultRoute.Targets = nil
	if got := fmt.Sprint(settings.FindMember(realTeam, asha).Choices(today)); got != "[{gemini-small gemini}]" {
		t.Errorf("a route without models is still offered: %s", got)
	}
}
