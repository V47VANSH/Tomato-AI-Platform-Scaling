package pipeline

import (
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// explained describes an explanation:  "b:named a:strategy | c:data_level". Behind the line are those left out.
func explained(world *world, question Question) (string, Explanation) {
	explanation := world.pipeline.Explain(world.t.Context(), question)
	var asked, leftOut []string
	for _, outlook := range explanation.Outlooks {
		text := outlook.Model.Name + ":" + string(outlook.Reason)
		if outlook.IsAsked {
			asked = append(asked, text)
		} else {
			leftOut = append(leftOut, text)
		}
	}
	return strings.TrimSpace(strings.Join(asked, " ") + " | " + strings.Join(leftOut, " ")), explanation
}

func TestTheReasonForEveryModel(t *testing.T) {
	world := newWorld(t)
	world.pipeline.conversations = pretendConversations{"team/default/conversation": "c"}
	world.document.Routes[0].KeepsModelSeconds = 600
	world.document.Routes[1].SlowAfterMs = 2000
	world.document.Routes[1].Strategy = "in_order"
	world.document.Providers[1].DataLevel = "confidential"
	world.document.Routes[4].Targets = append(world.document.Routes[4].Targets,
		config.TargetDocument{Model: "b", Rules: &config.RulesDocument{IsNeverStandIn: true}},
		config.TargetDocument{Model: "c", Rules: &config.RulesDocument{OnlyFor: []config.ConditionDocument{{About: "label", Label: "region", Values: []string{"south"}}}}},
	)
	for range 3 {
		world.pipeline.speeds.Add("b", time.Now(), 5*time.Second)
	}

	for _, testCase := range []struct {
		name     string
		level    config.DataLevel
		expected string
	}{
		{"auto", config.Internal, "c:conversation a:strategy b:strategy |"},
		{"b", config.Internal, "b:named c:conversation a:strategy |"},
		{"auto", config.Confidential, "b:strategy | a:data_level c:data_level"},
		{"backwards", config.Internal, "c:strategy a:strategy b:slow |"},
		{"without-tools", config.Internal, "a:strategy | b:never_stand_in c:condition"},
	} {
		question := world.question("team", testCase.name)
		question.DataLevel = testCase.level
		if got, explanation := explained(world, question); got != testCase.expected || explanation.Refusal != nil {
			t.Errorf("%s with %s data: %q and %v, expected %q", testCase.name, testCase.level, got, explanation.Refusal, testCase.expected)
		}
	}
	if len(world.providers.asked)+len(world.limiter.estimates) != 0 {
		t.Error("an explanation asked a model or a budget")
	}
}

// What it says must be what happens. All models fail here, so a real request goes through the whole list.
func TestAnExplanationIsWhatHappens(t *testing.T) {
	world := newWorld(t)
	for _, name := range []string{"a", "b", "c"} {
		world.says(name, behaviour{fails: providers.CallersMistake, status: 400})
	}
	everyError := &config.RulesDocument{GoOnAfter: []int{400}}
	for position := range world.document.Routes[0].Targets {
		world.document.Routes[0].Targets[position].Rules = everyError
		world.document.Routes[1].Targets[position].Rules = everyError
	}
	for _, name := range []string{"auto", "backwards"} {
		for _, level := range []config.DataLevel{config.Internal, config.Restricted} {
			question := world.question("team", name)
			question.DataLevel = level
			_, explanation := explained(world, question)
			var expected []string
			for _, outlook := range explanation.Outlooks {
				if outlook.IsAsked {
					expected = append(expected, outlook.Model.Name)
				}
			}
			_, problem := world.ask(question)
			if got := world.asked(); got != strings.Join(expected, " ") {
				t.Errorf("%s with %s data: %q were asked, and explained was %q", name, level, got, expected)
			}
			if refusal := explanation.Refusal; refusal != nil && *refusal != *problem {
				t.Errorf("%s with %s data: refused with %v, and explained was %v", name, level, problem, refusal)
			}
		}
	}
}

func TestAnExplanationKnowsWhoIsResting(t *testing.T) {
	world := newWorld(t)
	world.pipeline.HearBroken("a", 30*time.Second)
	_, explanation := explained(world, world.question("team", "auto"))
	first := explanation.Outlooks[0]
	if first.Model.Name != "a" || first.Breaker != "open" || first.RestsFor <= 0 || explanation.WouldAnswer().Name != "b" {
		t.Errorf("%s is %s for %s, and %v would answer", first.Model.Name, first.Breaker, first.RestsFor, explanation.WouldAnswer())
	}
	for _, name := range []string{"b", "c"} {
		world.pipeline.HearBroken(name, 30*time.Second)
	}
	if _, explanation := explained(world, world.question("team", "auto")); explanation.WouldAnswer() != nil {
		t.Errorf("%s would answer, although all are resting", explanation.WouldAnswer().Name)
	}
}

// A route can be given to another team. Which models stand behind it stays with the team that made it.
func TestAnotherTeamsRouteIsNotLaidOpen(t *testing.T) {
	world := newWorld(t)
	owner := "test-team"
	world.document.Routes[1].TeamID = &owner
	question := world.question("team", "backwards")
	got, explanation := explained(world, question)
	if len(explanation.Outlooks) != 1 || explanation.NotShown != 2 || explanation.Outlooks[0].Model != explanation.WouldAnswer() {
		t.Errorf("got %q and %d not shown", got, explanation.NotShown)
	}

	question.DataLevel = config.Restricted
	if got, explanation := explained(world, question); len(explanation.Outlooks) != 0 || explanation.NotShown != 3 || explanation.Refusal == nil {
		t.Errorf("refused, and got %q", got)
	}
}

func TestARefusalIsExplained(t *testing.T) {
	world := newWorld(t)
	list := world.give("team", "a", "default")
	list.Things[1].IsAllowed = false
	got, explanation := explained(world, world.question("team", "auto"))
	if got != "|" || explanation.Refusal == nil || explanation.Refusal.Code != chat.CodePermissionDenied {
		t.Errorf("got %q and %v", got, explanation.Refusal)
	}
}
