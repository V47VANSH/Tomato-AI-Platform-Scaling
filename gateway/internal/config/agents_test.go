package config

import (
	"testing"
	"time"
)

// What a person may not do, they cannot do through an agent either. And an agent gets nothing from the person's rights.
func TestAnAgentUsesOnlyWhatBothMayUse(t *testing.T) {
	shop := &ToolServer{ID: "shop", Name: "shop"}
	find, cancel, refund := &Tool{ID: "find", Server: shop}, &Tool{ID: "cancel", Server: shop}, &Tool{ID: "refund", Server: shop}
	offer := func(tools ...*Tool) (offered []OfferedTool) {
		for _, tool := range tools {
			offered = append(offered, OfferedTool{Tool: tool, Name: tool.ID})
		}
		return offered
	}
	settings := &Settings{toolDoors: map[string]*ToolDoor{
		"shop":    {ID: "shop", Name: "shop", Tools: offer(find, cancel, refund)},
		"support": {ID: "support", Name: "support", IsVirtual: true, Tools: offer(find, refund)},
	}}
	mayUse := func(ids ...string) *Key {
		permits := map[string]Permit{}
		for _, id := range ids {
			permits[id] = Permit{isAllowed: true}
		}
		return &Key{Access: &Access{ownTools: permits}, permissions: map[string]bool{useTools: true}}
	}
	agent := mayUse("find", "cancel", "support")
	noRight := mayUse("find", "cancel")
	noRight.permissions = nil

	for name, testCase := range map[string]struct {
		person *Key
		door   string
		want   []string
	}{
		"by its timetable":                          {nil, "shop", []string{"find", "cancel"}},
		"the person may less":                       {mayUse("find"), "shop", []string{"find"}},
		"the person may something else":             {mayUse("find", "refund"), "shop", []string{"find"}},
		"the person may nothing":                    {mayUse(), "shop", nil},
		"the role of the person has not this right": {noRight, "shop", nil},
		"both have the same choice of tools":        {mayUse("support"), "support", []string{"find", "refund"}},
		"the person has one of the tools itself":    {mayUse("refund"), "support", []string{"refund"}},
	} {
		key := agent
		if testCase.person != nil {
			key = agent.WorkingFor(testCase.person)
		}
		_, tools, isKnown := settings.FindDoor(key, testCase.door, time.Now())
		var got []string
		for _, tool := range tools {
			got = append(got, tool.Name)
		}
		if !isKnown || len(got) != len(testCase.want) {
			t.Errorf("%s: got %v", name, got)
			continue
		}
		for position, want := range testCase.want {
			if got[position] != want {
				t.Errorf("%s: got %v", name, got)
			}
		}
	}
}
