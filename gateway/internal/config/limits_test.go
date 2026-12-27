package config

import (
	"slices"
	"testing"
)

// Whose use is added up. A request that has nobody of this kind does not count in such a limit.
func TestWhoALimitCounts(t *testing.T) {
	team := &Team{ID: "support"}
	program := &Key{Team: team, OwnerKind: OwnedByApplication, ActorID: "key-1", Application: "chat"}
	person := &Key{Team: team, OwnerKind: OwnedByPerson, ActorID: "asha", Application: "playground"}
	agent := &Key{Team: team, OwnerKind: OwnedByAgent, ActorID: "agent-1", Application: "refunds"}

	for _, testCase := range []struct {
		forEach Counted
		key     *Key
		subject string
	}{
		{Together, program, "together"},
		{EachTeam, program, "team:support"},
		{EachPerson, person, "person:asha"},
		{EachPerson, agent.WorkingFor(person), "person:asha"},
		{EachPerson, agent, ""},
		{EachPerson, program, ""},
		{EachApplication, program, "application:support:chat"},
		{EachApplication, agent, "application:support:refunds"},
		{EachApplication, person, ""},
		{EachModel, program, "model:groq-large"},
		{EachProvider, program, "provider:groq"},
	} {
		limit := &Limit{ForEach: testCase.forEach}
		if got := limit.subjectOf(Situation{Key: testCase.key, Models: []string{"groq-large"}, Provider: "groq"}); got != testCase.subject {
			t.Errorf("for each %s, asked by %s: got %q, expected %q", testCase.forEach, testCase.key.ActorID, got, testCase.subject)
		}
	}
}

func TestWhichLimitsCountForARequest(t *testing.T) {
	about := func(subject Subject, value string) []Condition {
		return []Condition{{About: subject, Values: []string{value}}}
	}
	team := &Team{ID: "support", Limits: []*Limit{
		{Name: "all", ForEach: Together},
		{Name: "each person", ForEach: EachPerson},
		{Name: "only the chat", ForEach: Together, onlyFor: about(AboutApplication, "chat")},
		{Name: "only the shop", ForEach: Together, onlyFor: about(AboutApplication, "shop")},
		{Name: "all but the chat", ForEach: Together, except: about(AboutApplication, "chat")},
		{Name: "each model", ForEach: EachModel},
		{Name: "only the large model", ForEach: Together, onlyFor: about(AboutModel, "groq-large")},
		{Name: "all but the large model", ForEach: Together, except: about(AboutModel, "groq-large")},
		{Name: "each account", ForEach: EachProvider},
		{Name: "only groq", ForEach: Together, onlyFor: about(AboutProvider, "groq")},
		{Name: "only gemini", ForEach: Together, onlyFor: about(AboutProvider, "gemini")},
		{Name: "all but groq", ForEach: Together, except: about(AboutProvider, "groq")},
	}}
	situation := Situation{Key: &Key{Team: team, OwnerKind: OwnedByApplication, Application: "chat"}, Models: []string{"groq-large"}, Provider: "groq"}
	names := func(limits []CountedLimit) (all []string) {
		for _, limit := range limits {
			all = append(all, limit.Name)
		}
		return all
	}
	if got := names(team.FindLimits(situation)); !slices.Equal(got, []string{"all", "only the chat"}) {
		t.Errorf("whichever model answers: %q", got)
	}
	if got := names(team.FindModelLimits(situation)); !slices.Equal(got, []string{"each model", "only the large model", "each account", "only groq"}) {
		t.Errorf("for this model: %q", got)
	}
}
