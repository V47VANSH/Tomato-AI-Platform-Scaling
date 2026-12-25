package tools

import (
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

const (
	forAsha = `"sub":"asha","team":"ours",`
	forRavi = `"sub":"ravi","team":"strangers",`
)

func TestAnAgentUsesATool(t *testing.T) {
	world := start(t, asItIs)
	result := world.callWith(t, passFor(forAsha), "shop", "find_order", map[string]any{"order_id": "TF-1"})
	if result.IsError {
		t.Fatalf("the tool said %+v", result.Content[0])
	}
	trace := world.traces[0]
	if trace.ActorKind != "agent" || trace.AgentID == nil || *trace.AgentID != "helper" || trace.OnBehalfOf == nil || *trace.OnBehalfOf != "asha" {
		t.Errorf("the trace does not say who did it for whom: %+v", trace)
	}
	if result.Meta["tomato/request_id"] != trace.RequestID {
		t.Errorf("a program cannot find the trace of this call: %v", result.Meta)
	}
	if _, err := world.connect(t, "shop", passFor(forRavi)); err == nil {
		t.Error("somebody without access uses the shop through an agent")
	}
}

// The person is named, so they cannot allow it themselves. And what was allowed for one of them does not count for others.
func TestAnAgentWaitsForAPerson(t *testing.T) {
	world, people := startWithPeople(t, config.ToolRuleDocument{Outcome: "ask", Tools: []string{"shop/*"}})
	order := map[string]any{"order_id": "TF-1"}
	result := world.callWith(t, passFor(forAsha), "shop", "find_order", order)
	if result.Meta["tomato/error_code"] != "approval_needed" || result.Meta["tomato/waiting_call"] != "1" {
		t.Fatalf("a program does not learn that the call waits: %v", result.Meta)
	}
	call := people.asked[0]
	if call.PersonID == nil || *call.PersonID != "asha" || call.Application != "order-helper" {
		t.Errorf("a person is asked about %+v", call)
	}
	people.allowed[call.Fingerprint] = true
	if result := world.callWith(t, passFor(""), "shop", "find_order", order); !result.IsError {
		t.Error("what was allowed for Asha counts for the timetable too")
	}
	if text, isError := world.call(t, "shop", "find_order", order); !isError {
		t.Errorf("what was allowed for an agent counts for a key too: %q", text)
	}
	if result := world.callWith(t, passFor(forAsha), "shop", "find_order", order); result.IsError {
		t.Error("the allowed call was refused")
	}
}
