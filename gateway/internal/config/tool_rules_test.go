package config

import (
	"encoding/json/jsontext"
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
		{"amount", "equal", "500", `{"amount": 500.0}`, true},
		{"amount", "other", "500", `{"amount": "500"}`, false},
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
