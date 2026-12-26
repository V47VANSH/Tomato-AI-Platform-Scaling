package config

import (
	"encoding/json/jsontext"
	"slices"
	"testing"
)

func TestTheValuesThatARuleIsAbout(t *testing.T) {
	for _, testCase := range []struct {
		name, is, value, arguments string
		isAbout                    bool
	}{
		{"amount", "over", "500", `{"amount": 500.01}`, true},
		{"amount", "over", "500", `{"amount": 500}`, false},
		{"amount", "over", "500", `{"amount": "6e2"}`, true},
		{"amount", "under", "0", `{"amount": -5}`, true},
		{"amount", "under", "0", `{"amount": 0}`, false},
		{"amount", "equal", "500", `{"amount": 500.0}`, true},
		{"amount", "other", "500", `{"amount": "500"}`, false},
		{"amount", "other", "500", `{"amount": 500.0}`, false},
		{"amount", "other", "500", `{"amount": 600}`, true},
		{"body.country", "equal", "IN", `{"body": {"country": " in "}}`, true},
		{"country", "other", "IN", `{"country": "in"}`, true}, // perhaps another one for the tool
		{"country", "other", "IN", `{"country": "IN"}`, false},
		{"isUrgent", "equal", "true", `{"isUrgent": false}`, false},

		// What the rule does not understand, a person looks at.
		{"amount", "over", "500", `{}`, true},
		{"amount", "over", "500", `{"amount": null}`, true},
		{"amount", "over", "500", `{"amount": [1]}`, true},
		{"amount", "over", "500", `{"amount": "₹600"}`, true},
		{"amount", "over", "500", `{"amount": 1e999}`, true},
		{"amount", "over", "500", `{"amount": "NaN"}`, true},
		{"body.amount", "over", "500", `{"body": "600"}`, true},
	} {
		rule := ToolRule{demands: []ArgumentDocument{{Name: testCase.name, Is: testCase.is, Value: testCase.value}}}
		if rule.isAboutValues(jsontext.Value(testCase.arguments)) != testCase.isAbout {
			t.Errorf("%s %s %s: %s", testCase.name, testCase.is, testCase.value, testCase.arguments)
		}
	}
}

func TestTheToolsThatARuleIsAbout(t *testing.T) {
	tool := &Tool{Name: "cancel_order", Server: &ToolServer{Name: "shop"}, Effect: "destroy"}
	for _, testCase := range []struct {
		name    string
		rule    ToolRule
		isAbout bool
	}{
		{"all tools", ToolRule{}, true},
		{"this one", ToolRule{tools: []string{"shop/cancel_order"}}, true},
		{"all of its server", ToolRule{tools: []string{"shop/*"}}, true},
		{"another server whose name begins alike", ToolRule{tools: []string{"shop-2/*"}}, false},
		{"what destroys", ToolRule{effects: []ToolEffect{"write", "destroy"}}, true},
		{"what only reads", ToolRule{tools: []string{"shop/*"}, effects: []ToolEffect{"read"}}, false},
	} {
		if testCase.rule.isAbout(tool) != testCase.isAbout {
			t.Errorf("%s: it should be %t", testCase.name, testCase.isAbout)
		}
	}
}

func TestTheRulesForACall(t *testing.T) {
	tool := &Tool{Name: "refund", Server: &ToolServer{Name: "shop"}, Effect: "write"}
	inProduction := []Condition{{About: AboutEnvironment, Values: []string{"production"}}}
	team := &Team{toolRules: []*ToolRule{
		{Name: "large", demands: []ArgumentDocument{{Name: "amount", Is: "over", Value: "500"}}},
		{Name: "another tool", tools: []string{"shop/cancel"}},
		{Name: "in production", onlyFor: inProduction},
		{Name: "elsewhere", except: inProduction},
	}}
	situation := Situation{Key: &Key{Environment: "production"}}
	for arguments, expected := range map[string][]string{`{"amount": 600}`: {"large", "in production"}, `{"amount": 5}`: {"in production"}} {
		var got []string
		for _, rule := range team.FindToolRules(situation, tool, jsontext.Value(arguments)) {
			got = append(got, rule.Name)
		}
		if !slices.Equal(got, expected) {
			t.Errorf("%s: got %q", arguments, got)
		}
	}
}

func TestWhatARuleSays(t *testing.T) {
	for outcome, refuses := range map[string]bool{"ask": false, "refuse": true} {
		work := &preparation{}
		if rule := work.readToolRule(ToolRuleDocument{Name: "ours", Outcome: outcome}); rule.Refuses != refuses || work.problem != nil {
			t.Errorf("%s: got %+v and %v", outcome, rule, work.problem)
		}
	}
	work := &preparation{}
	if work.readToolRule(ToolRuleDocument{Name: "ours", Outcome: "maybe"}); work.problem == nil {
		t.Error("an unknown outcome was accepted")
	}
}
