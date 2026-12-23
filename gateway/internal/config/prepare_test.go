package config

import (
	"strings"
	"testing"
)

func names(route *Route) string {
	var found []string
	for _, target := range route.Targets {
		found = append(found, target.Model.Name)
	}
	return strings.Join(found, " ")
}

func TestAModelIsReadyToBeAsked(t *testing.T) {
	model := prepareExample(t).FindModel("groq-large")

	if model.ID != "01900000-0000-7000-8000-000000000101" || model.PriceID != "01900000-0000-7000-8000-000000000201" ||
		model.UpstreamName != "large-model" || model.IsTest {
		t.Errorf("got %+v", model)
	}
	expected := pretendProvider{"groq", "https://api.groq.com/openai/v1", "value of GROQ_API_KEY"}
	if model.Provider != expected {
		t.Errorf("it is connected to %+v", model.Provider)
	}
	facts := model.Facts
	if facts.Model != "groq-large" || facts.Provider != "groq" || !facts.SupportsTools || !facts.SupportsJSONSchema || facts.ContextWindow != 131072 ||
		facts.InputPrice != 13_000_000 || facts.OutputPrice != 52_000_000 || *facts.Quality != 0.8 {
		t.Errorf("routing would decide by %+v", facts)
	}
}

func TestAProviderWithoutCredentialGetsNoKey(t *testing.T) {
	model := prepareExample(t).FindModel("mock-a-ok")
	if expected := (pretendProvider{"mock-a", "http://mock-provider:8900/v1", ""}); model.Provider != expected {
		t.Errorf("it is connected to %+v", model.Provider)
	}
	if !model.IsTest {
		t.Error("the model of a test provider must be one for tests")
	}
}

func TestATeamFindsItsOwnRoutesAndTheSharedOnes(t *testing.T) {
	settings := prepareExample(t)
	owner := settings.FindKey(realKey).Team
	other := settings.FindKey(personsKey).Team

	if route := settings.FindRoute(owner, "support-chat"); route == nil || names(route) != "gemini-small groq-large" {
		t.Errorf("its own route is %+v", route)
	}
	if route := settings.FindRoute(owner, "default"); route == nil || route != owner.DefaultRoute {
		t.Errorf("the shared route is %+v", route)
	}
	if route := settings.FindRoute(other, "support-chat"); route != nil {
		t.Error("another team can use the route")
	}
	if settings.FindRoute(owner, "auto") != nil || settings.FindModel("auto") != nil {
		t.Error("an unknown name was found")
	}
}

func TestATeamsOwnRouteHidesASharedOneWithTheSameName(t *testing.T) {
	document := readExample(t)
	document.Routes[2].Name = "default"
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	if route := settings.FindRoute(settings.FindKey(realKey).Team, "default"); route.ID != document.Routes[2].ID {
		t.Errorf("got the route %s", route.ID)
	}
	if route := settings.FindRoute(settings.FindKey(personsKey).Team, "default"); route.ID != document.Routes[0].ID {
		t.Errorf("another team got the route %s", route.ID)
	}
}

func TestWhatAKeyMayDo(t *testing.T) {
	settings := prepareExample(t)
	application, person := settings.FindKey(realKey), settings.FindKey(personsKey)

	if application.Team.ID != realTeam || application.Team.IsTest || application.ExpiresAt != nil {
		t.Errorf("the application's key is %+v of %+v", application, application.Team)
	}
	if person.Team.ID != testTeam || !person.Team.IsTest || person.ExpiresAt == nil || person.OwnerKind != OwnedByPerson {
		t.Errorf("the person's key is %+v of %+v", person, person.Team)
	}
	if !application.MayBeUsedFor("models") || application.MayBeUsedFor("reports") {
		t.Error("the uses are wrong")
	}
	if application.Allows("development_keys.create") || !person.Allows("development_keys.create") {
		t.Error("the permissions are wrong")
	}
	if settings.FindKey("") != nil {
		t.Error("an unknown key was found")
	}
}

func TestOnlyTestTeamsMayUseTestModels(t *testing.T) {
	settings := prepareExample(t)
	realOne, testOne := settings.FindKey(realKey).Team, settings.FindKey(personsKey).Team
	pretend, genuine := settings.FindModel("mock-a-ok"), settings.FindModel("groq-large")

	if realOne.MayUse(pretend) {
		t.Error("a real team would get pretended answers")
	}
	if !testOne.MayUse(pretend) || !testOne.MayUse(genuine) || !realOne.MayUse(genuine) {
		t.Error("a team is kept from a model it may use")
	}
}

func TestAProviderWhoseKeyIsMissingIsSwitchedOff(t *testing.T) {
	withoutGroq := func(name string) string {
		if name == "GROQ_API_KEY" {
			return ""
		}
		return "a key"
	}
	settings, err := Prepare(readExample(t), withoutGroq, connect)
	if err != nil {
		t.Fatal(err)
	}
	if settings.FindModel("groq-large") != nil {
		t.Error("its model can still be found")
	}
	team := settings.FindKey(realKey).Team
	if names(team.DefaultRoute) != "gemini-small" {
		t.Errorf("the route asks %q", names(team.DefaultRoute))
	}
}

func TestSettingsThatDoNotFitTogetherAreRefused(t *testing.T) {
	stranger := "01900000-0000-7000-8000-000000000999"
	cases := []struct {
		name   string
		change func(*Document)
		reason string
	}{
		{"unknown provider", func(document *Document) { document.Models[0].Provider = "nobody" }, "groq-large names the unknown provider nobody"},
		{"unknown strategy", func(document *Document) { document.Routes[0].Strategy = "luck" }, "unknown strategy luck"},
		{"unknown model", func(document *Document) { document.Routes[0].Targets[0].Model = "nothing" }, "unknown model nothing"},
		{"route of an unknown team", func(document *Document) { document.Routes[2].TeamID = &stranger }, "unknown team " + stranger},
		{"unknown default route", func(document *Document) { document.Teams[0].DefaultRouteID = stranger }, "unknown default route " + stranger},
		{"key of an unknown team", func(document *Document) { document.Keys[0].TeamID = stranger }, "unknown team " + stranger},
		{"key with an unknown role", func(document *Document) { document.Keys[0].RoleID = stranger }, "unknown role " + stranger},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			document := readExample(t)
			testCase.change(&document)
			settings, err := prepareWithAllKeys(document)
			if settings != nil || err == nil {
				t.Fatal("it was accepted")
			}
			if !strings.Contains(err.Error(), testCase.reason) || !strings.Contains(err.Error(), version) {
				t.Errorf("the reason is %v", err)
			}
		})
	}
}

func TestTheFirstOfSeveralProblemsIsNamed(t *testing.T) {
	document := readExample(t)
	document.Models[0].Provider = "nobody"
	document.Keys[0].RoleID = "nothing"
	if _, err := prepareWithAllKeys(document); !strings.Contains(err.Error(), "nobody") {
		t.Errorf("got %v", err)
	}
}
