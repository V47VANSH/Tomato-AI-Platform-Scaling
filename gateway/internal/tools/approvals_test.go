package tools

import (
	"context"
	"errors"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

// pretendPeople allow a call once, or refuse it. What nobody has decided about waits.
type pretendPeople struct {
	allowed map[string]bool   // by fingerprint
	refused map[string]string // with the reason
	asked   []config.WaitingCall
	isAway  bool
}

func (*pretendPeople) Fingerprint(text string) string { return text }

func (people *pretendPeople) AskAboutCall(_ context.Context, call config.WaitingCall) (config.Decision, error) {
	if people.isAway {
		return config.Decision{}, errors.New("nobody is there")
	}
	people.asked = append(people.asked, call)
	if people.allowed[call.Fingerprint] {
		delete(people.allowed, call.Fingerprint)
		return config.Decision{ID: "1", Status: "approved"}, nil
	}
	if reason := people.refused[call.Fingerprint]; reason != "" {
		return config.Decision{ID: "1", Status: "refused", Reason: reason}, nil
	}
	return config.Decision{ID: "1", Status: "waiting"}, nil
}

func startWithPeople(t *testing.T, rule config.ToolRuleDocument) (*world, *pretendPeople) {
	t.Helper()
	people := &pretendPeople{allowed: map[string]bool{}, refused: map[string]string{}}
	rule.Name, rule.IsForAll = "Old orders", true
	return start(t, func(world *world) { world.people, world.rules = people, []config.ToolRuleDocument{rule} }), people
}

func TestACallWaitsForAPerson(t *testing.T) {
	world, people := startWithPeople(t, config.ToolRuleDocument{Outcome: "ask", Tools: []string{"shop/*"}})
	order := map[string]any{"order_id": "TF-1"}
	if text, isError := world.call(t, "shop", "find_order", order); !isError || !strings.Contains(text, "waits for the approval") {
		t.Fatalf("the caller was told %q", text)
	}
	if code := world.traces[0].ErrorCode; code == nil || *code != "approval_needed" || len(world.traces[0].Attempts) != 0 {
		t.Errorf("the trace is %+v", world.traces[0])
	}
	call := people.asked[0]
	if call.Tool != "shop/find_order" || call.Why != "Old orders" || call.TeamID != "ours" || call.PersonID != nil || call.Arguments != `{"order_id":"TF-1"}` {
		t.Errorf("a person is asked about %+v", call)
	}

	people.allowed[call.Fingerprint] = true
	if text, _ := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-2"}); !strings.Contains(text, "waits") {
		t.Errorf("the approval of another call was used: %q", text)
	}
	if text, isError := world.call(t, "shop", "find_order", order); isError {
		t.Errorf("an allowed call was refused: %q", text)
	}
	if text, _ := world.call(t, "shop", "find_order", order); !strings.Contains(text, "waits") {
		t.Errorf("an approval counted twice: %q", text)
	}
	people.refused[call.Fingerprint] = "It is too old"
	if text, isError := world.call(t, "shop", "find_order", order); !isError || !strings.Contains(text, "It is too old") {
		t.Errorf("the caller was told %q", text)
	}
}

func TestAPersonIsAskedWithoutPersonalData(t *testing.T) {
	world, people := startWithPeople(t, config.ToolRuleDocument{Outcome: "ask"})
	world.call(t, "shop", "find_order", map[string]any{"order_id": "asha@example.com"})
	if said := people.asked[0].Arguments; strings.Contains(said, "asha") {
		t.Errorf("they see %s", said)
	}
}

func TestNothingHappensIfNobodyCanBeAsked(t *testing.T) {
	world, people := startWithPeople(t, config.ToolRuleDocument{Outcome: "ask"})
	people.isAway = true
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-1"}); !isError || !strings.Contains(text, "cannot ask") {
		t.Errorf("the caller was told %q", text)
	}
	if len(world.traces[0].Attempts) != 0 {
		t.Error("the tool was called")
	}
}

func TestARuleForbidsACall(t *testing.T) {
	world, people := startWithPeople(t, config.ToolRuleDocument{
		Outcome: "refuse", Arguments: []config.ArgumentDocument{{Name: "order_id", Is: "equal", Value: "TF-9"}},
	})
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-9"}); !isError || !strings.Contains(text, `"Old orders" does not allow`) {
		t.Errorf("the caller was told %q", text)
	}
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-1"}); isError || len(people.asked) != 0 {
		t.Errorf("a call that the rule is not about was stopped: %q", text)
	}
}
