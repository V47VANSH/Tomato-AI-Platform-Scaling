package config

import (
	"crypto/ed25519"
	"net/netip"
	"slices"
	"strings"
	"testing"
	"time"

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
	expected := pretendProvider{"groq", "https://api.groq.com/openai/v1", "value of GROQ_API_KEY", ""}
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
	if expected := (pretendProvider{"mock-a", "http://mock-provider:8900/v1", "", ""}); model.Provider != expected {
		t.Errorf("it is connected to %+v", model.Provider)
	}
	if !model.IsTest {
		t.Error("the model of a test provider must be one for tests")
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
	if !real.MayBeUsedFor("models") || !real.MayBeUsedFor("tools") {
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

func TestACustomModelBringsItsKey(t *testing.T) {
	model := prepareExample(t).FindModel("own-server")
	if expected := (pretendProvider{"own-server", "https://models.example/v1", "invented-credential", "invented-too"}); model.Provider != expected {
		t.Errorf("it is connected to %+v", model.Provider)
	}
}

func TestACustomModelIsConnectedCarefully(t *testing.T) {
	custom := map[string]bool{}
	_, err := Prepare(readExample(t), Credentials{Getenv: allKeys, Box: ourBox()}, func(provider ProviderDocument, _ Secrets) providers.Provider {
		custom[provider.Name] = provider.IsCustom
		return pretendProvider{}
	})
	if err != nil || !custom["own-server"] || custom["groq"] || custom["mock-a"] {
		t.Errorf("got %v and %v", custom, err)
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
	if _, isKnown := settings.FindKey(realKey).Access.Find("groq-large"); isKnown {
		t.Error("it is still in the access list")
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
		{"key with an unknown access list, as in an old copy", func(document *Document) { document.Keys[0].Access = 0 }, "unknown access list 0"},
		{"member with an unknown access list", func(document *Document) { document.Members[0].Access = 9 }, "unknown access list 9"},
		{"access to an unknown thing", func(document *Document) { document.Access[1].Things[0].ID = stranger }, "unknown model mock-a-ok"},
		{"access with a name for two things", func(document *Document) { document.Everyone[0].Name = "groq-large" }, "the name groq-large twice"},
		{"agent of an unknown team", func(document *Document) { document.Agents[0].TeamID = stranger }, "unknown team " + stranger},
		{"agent with an unknown role", func(document *Document) { document.Agents[0].RoleID = stranger }, "unknown role " + stranger},
		{"agent with an unknown access list", func(document *Document) { document.Agents[0].Access = 9 }, "unknown access list 9"},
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

func TestFromWhereAKeyWorks(t *testing.T) {
	key := &Key{networks: []netip.Prefix{netip.MustParsePrefix("203.0.113.0/24"), netip.MustParsePrefix("2001:db8::/32")}}
	for address, works := range map[string]bool{"203.0.113.9": true, "2001:db8::1": true, "203.0.114.9": false} {
		if key.WorksFrom(netip.MustParseAddr(address)) != works {
			t.Errorf("%s: it should be %t", address, works)
		}
	}
	if key.WorksFrom(netip.Addr{}) { // nobody knows from where it comes
		t.Error("it works from an unknown address")
	}
	if !(&Key{}).WorksFrom(netip.Addr{}) {
		t.Error("a key without networks works from everywhere")
	}
}

func TestTextsAreOnlyKeptIfBothWantIt(t *testing.T) {
	for _, testCase := range []struct{ team, application, keeps bool }{{true, true, true}, {true, false, false}, {false, true, false}} {
		if keepsTexts(&Team{KeepsTexts: testCase.team}, testCase.application) != testCase.keeps {
			t.Errorf("%+v", testCase)
		}
	}
	if keepsTexts(nil, true) {
		t.Error("kept for nobody")
	}
}

func TestTimesAndPricesOfTheSettings(t *testing.T) {
	document := readExample(t)
	yes, five := true, int64(5)
	document.Routes[0].KeepsModelSeconds, document.Routes[0].SlowAfterMs = 60, 700
	document.Models[0].CacheReadPrice, document.Models[0].CacheWritePrice = &five, nil
	settings, err := prepareWithAllKeys(document)
	if err != nil {
		t.Fatal(err)
	}
	route := settings.sharedRoutes[document.Routes[0].Name]
	if route.KeepsModelFor != time.Minute || route.SlowAfter != 700*time.Millisecond || route.IsPersonal {
		t.Errorf("got %+v", route)
	}
	if model := settings.FindModel(document.Models[0].Name); model.CacheReadPrice != 5 || model.CacheWritePrice != document.Models[0].InputPrice {
		t.Errorf("got the prices %d and %d", model.CacheReadPrice, model.CacheWritePrice)
	}
	if kept := settings.FindKey(realKey).Team.Cache; kept == nil || kept.Lasts != time.Hour {
		t.Errorf("answers are kept for %+v", kept)
	}

	// An old copy does not say whether answers are personal. Then they are, and nobody else gets them.
	for _, isPersonal := range []*bool{nil, &yes} {
		document.Routes[0].IsPersonal = isPersonal
		settings, err := prepareWithAllKeys(document)
		if err != nil || !settings.sharedRoutes[document.Routes[0].Name].IsPersonal {
			t.Errorf("got an open route, and %v", err)
		}
	}
}
