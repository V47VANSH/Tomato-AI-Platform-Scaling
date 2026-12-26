package config

import (
	"testing"

	"tomato-ai-platform/gateway/internal/guardrails"
)

func TestWhatACheckDoesWhenItFindsSomething(t *testing.T) {
	for _, testCase := range []struct {
		document CheckDocument
		action   Action
		isBroken bool
	}{
		{CheckDocument{Kind: "secrets", WhenFound: "hide"}, Hide, false},
		{CheckDocument{Kind: "secrets", WhenFound: "note"}, Note, false},
		{CheckDocument{Kind: "hidden_instructions", WhenFound: "hide"}, Refuse, false}, // nothing in the text could be taken out
		{CheckDocument{Kind: "words", WhenFound: "refuse", Patterns: []string{"("}}, Refuse, true},
	} {
		check, err := ReadCheck(testCase.document)
		if err != nil || check.WhenFound != testCase.action || check.IsBroken != testCase.isBroken || check.PassesIfFailed {
			t.Errorf("%+v: got %+v and %v", testCase.document, check, err)
		}
	}
	if check, err := ReadCheck(CheckDocument{Kind: "secrets", WhenFound: "hide", IfItFails: "pass"}); err != nil || !check.PassesIfFailed {
		t.Errorf("got %+v and %v", check, err)
	}
	if _, err := ReadCheck(CheckDocument{Kind: "secrets", WhenFound: "wonder"}); err == nil {
		t.Error("an unknown action was accepted")
	}
}

// Otherwise a check that cannot work would look as if it had found nothing.
func TestACheckThatHasNobodyToAskIsBroken(t *testing.T) {
	work := &preparation{models: map[string]*Model{
		"chat": {ID: "chat", Kind: Chat}, "moderation": {ID: "moderation", Kind: Moderation}, "service": {ID: "service", Kind: Service},
	}}
	for _, testCase := range []struct {
		kind, model string
		isBroken    bool
	}{
		{"harmful", "moderation", false}, {"harmful", "chat", true}, {"harmful", "gone", true},
		{"web", "service", false}, {"web", "moderation", true},
		{"secrets", "", false},
	} {
		check := work.readCheck(GuardrailGroupDocument{Name: "ours"}, CheckDocument{Kind: testCase.kind, WhenFound: "refuse", ModelID: testCase.model})
		policy := &Policy{Checks: []PolicyCheck{check}}
		if check.IsBroken != testCase.isBroken || policy.AsksOutside() != (testCase.kind != "secrets") {
			t.Errorf("%s with %q: broken is %t, asks outside is %t", testCase.kind, testCase.model, check.IsBroken, policy.AsksOutside())
		}
	}
}

func TestWhereAPolicyLooks(t *testing.T) {
	policy := (&preparation{}).readPolicy(PolicyDocument{Places: []string{"question"}})
	if !policy.LooksAt(guardrails.InQuestion) || policy.LooksAt(guardrails.InAnswer) {
		t.Errorf("got %+v", policy)
	}
}
