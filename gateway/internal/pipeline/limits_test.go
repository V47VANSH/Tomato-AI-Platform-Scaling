package pipeline

import (
	"log/slog"
	"strings"
	"testing"
	"testing/synctest"

	"tomato-ai-platform/gateway/internal/config"
)

func (world *world) addLimit(change func(*config.LimitDocument)) {
	amount := int64(500_000_000)
	limit := config.LimitDocument{ID: "limit", Name: "Daily", IsForAll: true, ForEach: "together", Period: "day", MicroRupees: &amount}
	change(&limit)
	world.document.Limits = append(world.document.Limits, limit)
}

// inPretendedTime lets a test wait for a pretend provider without waiting itself.
func inPretendedTime(test func(*testing.T)) func(*testing.T) {
	return func(t *testing.T) { synctest.Test(t, test) }
}

// The key of the team "team" belongs to an application, and the one of a person has the conditions of a person.
func TestALimitCountsForWhomItIsMeant(t *testing.T) {
	application, person := "application", "person"
	cases := []struct {
		name    string
		owner   string
		change  func(*config.LimitDocument)
		subject string // "": it does not count
	}{
		{"together", application, func(*config.LimitDocument) {}, "together"},
		{"a team", application, func(limit *config.LimitDocument) { limit.ForEach = "team" }, "team:team"},
		{"a person", person, func(limit *config.LimitDocument) { limit.ForEach = "person" }, "person:asha"},
		{"a program is no person", application, func(limit *config.LimitDocument) { limit.ForEach = "person" }, ""},
		{"an application", application, func(limit *config.LimitDocument) { limit.ForEach = "application" }, "application:team:shop"},
		{"a person is no application", person, func(limit *config.LimitDocument) { limit.ForEach = "application" }, ""},
		{"another team", application, func(limit *config.LimitDocument) { limit.IsForAll, limit.TeamIDs = false, []string{"test-team"} }, ""},
		{"only production", application, func(limit *config.LimitDocument) {
			limit.OnlyFor = []config.ConditionDocument{{About: "environment", Values: []string{"production"}}}
		}, ""},
		{"not this person", person, func(limit *config.LimitDocument) {
			limit.Except = []config.ConditionDocument{{About: "person", Values: []string{"asha"}}}
		}, ""},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, inPretendedTime(func(t *testing.T) {
			world := newWorld(t)
			world.addLimit(testCase.change)
			key := &world.document.Keys[0]
			key.OwnerKind, key.ActorID, key.Application, key.Environment = testCase.owner, "asha", "shop", "staging"
			answer, problem := world.ask(world.question("team", "auto"))
			if problem != nil {
				t.Fatal(problem)
			}
			answer.Finish(t.Context())
			counted := world.limiter.asked[0].Limits
			if testCase.subject == "" && len(counted) != 0 || testCase.subject != "" && (len(counted) != 1 || counted[0].Subject != testCase.subject) {
				t.Errorf("counted for %+v", counted)
			}
			if len(world.limiter.asked) != 1 || world.limiter.settled[0].Requests != 1 {
				t.Errorf("asked %d times, settled %+v", len(world.limiter.asked), world.limiter.settled)
			}
		}))
	}
}

func TestAModelWithNothingLeftIsPassedOver(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.addLimit(func(limit *config.LimitDocument) { limit.ForEach = "model" })
		world.limiter.usedUp = "model:a"
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil || answer.Model.Name != "b" || answer.Attempts[0].Result != OverLimit || answer.Fallbacks != 1 {
			t.Fatalf("got %+v, %v", answer.Attempts, problem)
		}
		answer.Finish(t.Context())
		if asked := world.limiter.asked; len(asked) != 3 || !asked[1].IsPart || asked[2].Request != asked[0].Request+"/model b" {
			t.Errorf("asked %+v", asked)
		}
		if settled := world.limiter.settled; len(settled) != 2 || settled[0] != settled[1] || settled[0].Tokens == 0 {
			t.Errorf("settled %+v", settled)
		}
	})
}

// One account has the models a and c. When it has nothing left, neither is asked, and the other provider answers.
func TestAnAccountWithNothingLeftIsPassedOver(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		for position := range world.document.Models {
			if name := world.document.Models[position].Name; name == "c" {
				world.document.Models[position].Provider = world.document.Models[0].Provider
			}
		}
		account := world.document.Models[0].Provider
		world.addLimit(func(limit *config.LimitDocument) {
			limit.OnlyFor = []config.ConditionDocument{{About: "provider", Values: []string{account}}}
		})
		world.limiter.usedUp = "together"
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil || answer.Model.Name != "b" || answer.Attempts[0].Result != OverLimit {
			t.Fatalf("got %+v, %v", answer.Attempts, problem)
		}
		answer.Finish(t.Context())
		if asked := world.limiter.asked; len(asked) != 2 || !asked[1].IsPart {
			t.Errorf("asked %+v", asked) // once for the team, once for the account, and never for the other provider
		}
	})
}

func TestARequestForThatModelAloneIsRefused(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.addLimit(func(limit *config.LimitDocument) { limit.ForEach, limit.IsCompanys = "model", true })
		world.limiter.usedUp = "model:a"
		_, problem := world.ask(world.question("team", "without-tools"))
		if problem == nil || problem.Status != 429 || problem.Message != `The limit "Daily" of the company is used up: ₹500 for each model for today. The next one begins at midnight in India.` {
			t.Errorf("got %+v", problem)
		}
		if len(world.providers.asked) != 0 {
			t.Error("the model was asked all the same")
		}
	})
}

func TestLimitsThatWeDoNotUnderstandStopNewSettings(t *testing.T) {
	for word, change := range map[string]func(*config.LimitDocument){
		"galaxy":  func(limit *config.LimitDocument) { limit.ForEach = "galaxy" },
		"century": func(limit *config.LimitDocument) { limit.Period = "century" },
		"weather": func(limit *config.LimitDocument) { limit.OnlyFor = []config.ConditionDocument{{About: "weather"}} },
		"nobody":  func(limit *config.LimitDocument) { limit.IsForAll, limit.TeamIDs = false, []string{"nobody"} },
	} {
		world := newWorld(t)
		world.addLimit(change)
		if _, err := config.Prepare(world.document, config.Credentials{}, world.providers.connect); err == nil || !strings.Contains(err.Error(), word) {
			t.Errorf("%s: %v", word, err)
		}
	}
}

// Developers look into the log when something is wrong. A line for each good request would hide the one that matters.
func TestTheLogStaysEmptyWhenAllGoesWell(t *testing.T) {
	usual, log := slog.Default(), &strings.Builder{}
	slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
	defer slog.SetDefault(usual)
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.addLimit(func(limit *config.LimitDocument) { limit.ForEach = "model" })
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil {
			t.Fatal(problem)
		}
		answer.Finish(t.Context())
		box := newToolbox(world)
		box.change(func(key *config.Key) { key.PerMinute = new(5) })
		if _, _, problem := box.use(""); problem != nil {
			t.Fatal(problem)
		}
	})
	if log.String() != "" {
		t.Errorf("it says %s", log)
	}
}
