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

func TestEachRouteHasItsOwnAnswer(t *testing.T) {
	allowed, refused, ofAll, unknown := &Route{}, &Route{}, &Route{}, &Route{}
	access := &Access{
		own:      map[string]Permit{"a": {Route: allowed, isAllowed: true}, "b": {Route: refused}, "c": {Model: &Model{}, isAllowed: true}},
		everyone: map[string]Permit{"d": {Route: ofAll, isAllowed: true}, "e": {Route: refused, isAllowed: true}}, // what is said about them counts more
	}
	for name, test := range map[string]struct {
		route    *Route
		expected bool
	}{"allowed": {allowed, true}, "refused": {refused, false}, "of all": {ofAll, true}, "unknown": {unknown, false}} {
		if got := access.MayUse(test.route, today); got != test.expected {
			t.Errorf("%s: got %t", name, got)
		}
	}
}

// The control plane never writes such lists. If it does by mistake, this is the second lock.
func TestARouteGivesNoRealTeamAPretendedAnswer(t *testing.T) {
	document := readExample(t)
	document.Routes[0].Targets = []TargetDocument{{Model: "mock-a-ok"}, {Model: "own-server"}, {Model: "groq-large", EndsAt: &today}, {Model: "gemini-small"}}
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	route := settings.sharedRoutes["default"]
	for key, expected := range map[string]string{
		realKey:    "own-server gemini-small",
		personsKey: "mock-a-ok own-server gemini-small", // a test team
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
		"[{default tomato } {gemini-small gemini } {groq-large groq } {own-server own-server } {support-chat tomato }]": settings.FindKey(realKey),
		"[{default tomato } {gemini-small gemini } {groq-large groq } {mock-a-ok mock-a } {test tomato }]":              settings.FindKey(personsKey),
		"[{default tomato } {gemini-small gemini }]":                                                                    settings.FindMember(realTeam, asha),
	} {
		if got := fmt.Sprint(key.Choices(today)); got != expected {
			t.Errorf("got %s", got)
		}
	}

	settings.FindKey(realKey).Team.DefaultRoute.Targets = nil
	if got := fmt.Sprint(settings.FindMember(realTeam, asha).Choices(today)); got != "[{gemini-small gemini }]" {
		t.Errorf("a route without models is still offered: %s", got)
	}
}

func TestAVirtualServerIsEmptyForWhoeverMayNotUseIt(t *testing.T) {
	over, later := today, today.Add(time.Second)
	settings := &Settings{toolDoors: map[string]*ToolDoor{"support": {ID: "support", IsVirtual: true, Tools: []OfferedTool{
		{Name: "find", Tool: &Tool{ID: "find"}}, {Name: "lost", Tool: &Tool{ID: "lost"}, endsAt: &over}, {Name: "soon lost", Tool: &Tool{ID: "soon"}, endsAt: &later},
	}}}}
	for name, test := range map[string]struct {
		permits map[string]Permit
		right   string
		count   int
		isKnown bool
	}{
		"allowed":            {map[string]Permit{"support": {isAllowed: true}}, useTools, 2, true},
		"known, not allowed": {map[string]Permit{"support": {}}, useTools, 0, true},
		"it is over":         {map[string]Permit{"support": {isAllowed: true, endsAt: &over}}, useTools, 0, true},
		"without the right":  {map[string]Permit{"support": {isAllowed: true}}, useKnowledge, 0, true},
		"of another team":    {nil, useTools, 0, false},
		"only its tools":     {map[string]Permit{"find": {isAllowed: true}}, useTools, 0, false},
	} {
		key := &Key{Access: &Access{ownTools: test.permits}, permissions: map[string]bool{test.right: true}}
		_, tools, isKnown := settings.FindDoor(key, "support", today)
		if len(tools) != test.count || isKnown != test.isKnown {
			t.Errorf("%s: %d tools, known %t", name, len(tools), isKnown)
		}
	}
}

func TestWhatTheSettingsSayAboutToolsAndPrompts(t *testing.T) {
	document := readExample(t)
	document.ToolServers[0].SignIn = signInOfPerson
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	personal, other := settings.toolDoors[document.ToolServers[0].Name].Tools[0], settings.toolDoors[document.ToolServers[1].Name].Tools[0]
	if !personal.Server.IsPersonal || other.Server.IsPersonal {
		t.Error("everybody signs in themselves at the first server, and at no other one")
	}
	if door := settings.toolDoors["orders-support"]; !door.IsVirtual || len(door.Tools) != 1 || door.Tools[0].Name != "order" {
		t.Errorf("the virtual server has %+v", door.Tools)
	}
	prompt, _ := settings.FindKey(realKey).Access.FindPrompt("support-refund-reply")
	if first, second := prompt.Prompt.Versions[1], prompt.Prompt.Versions[2]; first.AnswerSchema != nil || second.AnswerSchema.Kind() != '{' {
		t.Errorf("the forms of the answers are %s and %s", first.AnswerSchema, second.AnswerSchema)
	}
}
