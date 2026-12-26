package api

import (
	"maps"
	"strings"
	"testing"
)

func TestLabels(t *testing.T) {
	for header, expected := range map[string]map[string]string{
		"":                          nil,
		"region=south":              {"region": "south"},
		" region=south ,tier=Gold1": {"region": "south", "tier": "Gold1"},
	} {
		if got, problem := readLabels(header); problem != nil || !maps.Equal(got, expected) {
			t.Errorf("%q: got %v and %v", header, got, problem)
		}
	}
	if got, problem := readLabels("a=1,b=1,c=1,d=1,e=1,f=1,g=1,h=1,i=1,j=1"); problem != nil || len(got) != mostLabels {
		t.Errorf("ten labels are allowed, got %v and %v", got, problem)
	}
	for _, header := range []string{
		"region", "region=", "=south", "Region=south", "region=south,region=west", "region=south,", "a=\x00", "a=" + strings.Repeat("x", 101),
		"a=1,b=1,c=1,d=1,e=1,f=1,g=1,h=1,i=1,j=1,k=1",
	} {
		if got, problem := readLabels(header); problem == nil || problem.Param != labelsHeader {
			t.Errorf("%q: got %v and %v", header, got, problem)
		}
	}
}
