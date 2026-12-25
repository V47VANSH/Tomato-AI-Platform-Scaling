package auth

import (
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

const (
	anAgent    = "01900000-0000-7000-8000-000000000c01"
	passHeader = `{"alg":"EdDSA","kid":"81ebc23c","typ":"tomato-pass+jwt"}`
)

func TestAnAgentWorksForAPerson(t *testing.T) {
	example, known := readPassExample(t), withKey(t, unchanged)
	caller, problem := Check(t.Context(), known, Proof{Authorization: "Bearer " + strings.Join(example.OfAgent, ".")}, whileItLasts)
	if problem != nil {
		t.Fatal(problem)
	}
	key := caller.Key
	if key.OwnerKind != config.OwnedByAgent || key.ActorID != anAgent || key.Person() != example.Person || key.Application != "order-helper" {
		t.Errorf("the caller is %+v", key)
	}
	if key.Team.ID == example.Team {
		t.Error("the team of the person pays, and not that of the agent")
	}
	if known.settings.FindAgent(anAgent).OnBehalfOf != nil {
		t.Error("the next one who comes with this agent would be taken for this person")
	}
}

func TestPassesOfAgents(t *testing.T) {
	example := readPassExample(t)
	for _, testCase := range []struct{ name, claims, refusal string }{
		{"by its timetable, for nobody", `{"agent":"` + anAgent + `","exp":1893456300}`, ""},
		{"switched off", `{"agent":"01900000-0000-7000-8000-000000000c99","exp":1893456300}`, "switched off"},
		{"for somebody who has left", `{"agent":"` + anAgent + `","sub":"01900000-0000-7000-8000-000000000799","team":"` + example.Team + `","exp":1893456300}`, "no longer a member"},
		{"for a person without their team", `{"agent":"` + anAgent + `","sub":"` + example.Person + `","exp":1893456300}`, "no longer a member"},
	} {
		secret := sign(example.SigningKey, passHeader, testCase.claims)
		caller, problem := Check(t.Context(), withKey(t, unchanged), Proof{Authorization: "Bearer " + secret}, whileItLasts)
		switch {
		case testCase.refusal == "" && (problem != nil || caller.Key.Person() != ""):
			t.Errorf("%s: %v", testCase.name, problem)
		case testCase.refusal != "" && (problem == nil || problem.Status != http.StatusForbidden || !strings.Contains(problem.Message, testCase.refusal)):
			t.Errorf("%s: got %v", testCase.name, problem)
		}
	}
}
