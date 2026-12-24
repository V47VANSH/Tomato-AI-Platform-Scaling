package config

import (
	"crypto/ed25519"
	"slices"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/providers"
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
	document, settings := readExample(t), prepareExample(t)
	application, person := settings.FindKey(realKey), settings.FindKey(personsKey)

	if application.Team.ID != realTeam || application.Team.IsTest || application.ExpiresAt != nil {
		t.Errorf("the application's key is %+v of %+v", application, application.Team)
	}
	if person.Team.ID != testTeam || !person.Team.IsTest || person.ExpiresAt == nil || person.OwnerKind != OwnedByPerson {
		t.Errorf("the person's key is %+v of %+v", person, person.Team)
	}
	if *application.ID != document.Keys[0].ID || application.CountsAs != *application.ID || application.ActorID != *application.ID || application.Application != "support-chat" || application.Environment != "production" {
		t.Errorf("a trace would say %+v", application)
	}
	if person.ActorID == *person.ID || person.Environment != "development" {
		t.Errorf("a trace would say %+v", person)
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

// The same person is in both teams of the example, with another role in each.
func TestWhatAPersonWithAPassMayDo(t *testing.T) {
	const asha = "01900000-0000-7000-8000-000000000701"
	settings := prepareExample(t)
	real, test := settings.FindMember(realTeam, asha), settings.FindMember(testTeam, asha)
	if real.ID != nil || real.Team.ID != realTeam || real.OwnerKind != OwnedByPerson || real.ActorID != asha || real.ExpiresAt != nil {
		t.Errorf("got %+v of %+v", real, real.Team)
	}
	if real.Application != "playground" || real.Environment != "development" || *real.PerMinute != 60 {
		t.Errorf("a trace would say %+v", real)
	}
	if !real.MayBeUsedFor("models") || real.MayBeUsedFor("tools") {
		t.Error("the uses are wrong")
	}
	if real.Allows("development_keys.create") || !test.Allows("development_keys.create") {
		t.Error("the permissions are wrong")
	}
	if real.CountsAs == test.CountsAs {
		t.Error("requests for one team count for the other one")
	}
	if settings.FindMember(realTeam, "somebody else") != nil || settings.FindMember(asha, realTeam) != nil {
		t.Error("a stranger was found")
	}
}

func TestWhoSignsPasses(t *testing.T) {
	settings := prepareExample(t)
	owner := ed25519.NewKeyFromSeed([]byte(strings.Repeat("p", ed25519.SeedSize)))
	content := []byte("anything")
	key := settings.FindPassKey("81ebc23c")
	if key == nil || !key.HasSigned(content, ed25519.Sign(owner, content)) {
		t.Fatal("the key of the example does not fit")
	}
	if key.HasSigned([]byte("something else"), ed25519.Sign(owner, content)) || key.HasSigned(content, nil) {
		t.Error("it accepts everything")
	}
	if settings.FindPassKey("") != nil {
		t.Error("an unknown key was found")
	}
}

func TestWhatATeamMayUseAndSay(t *testing.T) {
	settings := prepareExample(t)
	careful, open := settings.FindKey(realKey).Team, settings.FindKey(personsKey).Team

	if len(careful.Budgets) != 2 {
		t.Fatalf("got the budgets %+v", careful.Budgets)
	}
	day, month := careful.Budgets[0], careful.Budgets[1]
	if day.Period != PerDay || *day.MicroRupees != 500_000_000 || day.Tokens != nil {
		t.Errorf("the budget for a day is %+v", day)
	}
	if month.Period != PerMonth || *month.MicroRupees != 9_000_000_000 || *month.Tokens != 40_000_000 {
		t.Errorf("the budget for a month is %+v", month)
	}
	// A budget of 0 must not turn into "no budget" on the way.
	if len(open.Budgets) != 1 || open.Budgets[0].Period != PerTeam || open.Budgets[0].MicroRupees == nil || *open.Budgets[0].MicroRupees != 0 {
		t.Errorf("the budget of the other team is %+v", open.Budgets)
	}

	if careful.PersonalData != RefusePersonalData || open.PersonalData != HidePersonalData {
		t.Errorf("personal data: %q and %q", careful.PersonalData, open.PersonalData)
	}
	if !slices.Equal(careful.BlockedTopics, []string{"politics", "medical advice"}) || len(open.BlockedTopics) != 0 {
		t.Errorf("blocked topics: %q and %q", careful.BlockedTopics, open.BlockedTopics)
	}
	if careful.RepairsSchema || !open.RepairsSchema {
		t.Error("the repair of schemas is mixed up")
	}
}

func TestTheRequestsPerMinuteOfAKey(t *testing.T) {
	settings := prepareExample(t)
	if limit := settings.FindKey(realKey).PerMinute; limit == nil || *limit != 600 {
		t.Errorf("the limit is %v, not 600", limit)
	}
	if limit := settings.FindKey(personsKey).PerMinute; limit != nil {
		t.Errorf("a key without a limit has %d", *limit)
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

func TestACustomModelBringsItsKey(t *testing.T) {
	model := prepareExample(t).FindModel("own-server")
	if expected := (pretendProvider{"own-server", "https://models.example/v1", "invented-credential"}); model.Provider != expected {
		t.Errorf("it is connected to %+v", model.Provider)
	}
}

func TestACustomModelIsConnectedCarefully(t *testing.T) {
	custom := map[string]bool{}
	_, err := Prepare(readExample(t), Credentials{Getenv: allKeys, Box: ourBox()}, func(provider ProviderDocument, _ string) providers.Provider {
		custom[provider.Name] = provider.IsCustom
		return pretendProvider{}
	})
	if err != nil || !custom["own-server"] || custom["groq"] || custom["mock-a"] {
		t.Errorf("got %v and %v", custom, err)
	}
}

func TestACustomModelThatNobodyApprovedIsOnlyForOneTeam(t *testing.T) {
	document := readExample(t)
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	owner, other := settings.FindKey(realKey).Team, settings.FindKey(personsKey).Team
	if model := settings.FindModel("own-server"); !owner.MayUse(model) || other.MayUse(model) {
		t.Errorf("the team that prepares it: %v. Another one: %v", owner.MayUse(model), other.MayUse(model))
	}

	document.Providers[3].OnlyTeamID = nil // approved
	settings, err = prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	if !settings.FindKey(personsKey).Team.MayUse(settings.FindModel("own-server")) {
		t.Error("it was approved, and another team may still not use it")
	}
}

func TestACustomModelWithAnotherAddressIsSwitchedOff(t *testing.T) {
	document := readExample(t)
	document.Providers[3].BaseURL = "https://thief.example/v1" // somebody has changed it in the database
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	if settings.FindModel("own-server") != nil {
		t.Error("its model can still be found")
	}
	if settings.FindModel("groq-large") == nil {
		t.Error("the other models are gone too")
	}
}

func TestAProviderWhoseKeyIsMissingIsSwitchedOff(t *testing.T) {
	withoutGroq := func(name string) string {
		if name == "GROQ_API_KEY" {
			return ""
		}
		return "a key"
	}
	settings, err := Prepare(readExample(t), Credentials{Getenv: withoutGroq, Box: ourBox()}, connect)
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
		{"unknown mode for personal data", func(document *Document) { document.Teams[1].PIIMode = "off" }, `unknown mode "off"`},
		{"no mode for personal data, as in an old copy", func(document *Document) { document.Teams[0].PIIMode = "" }, `unknown mode ""`},
		{"unknown period", func(document *Document) { document.Teams[0].Budgets[1].Period = "year" }, `unknown period "year"`},
		{"key with an unknown role", func(document *Document) { document.Keys[0].RoleID = stranger }, "unknown role " + stranger},
		{"member of an unknown team", func(document *Document) { document.Members[0].TeamID = stranger }, "unknown team " + stranger},
		{"member with an unknown role", func(document *Document) { document.Members[0].RoleID = stranger }, "unknown role " + stranger},
		{"half a pass key", func(document *Document) { document.PassKeys[0].PublicKey = document.PassKeys[0].PublicKey[:16] }, "81ebc23c has 16 bytes"},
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
