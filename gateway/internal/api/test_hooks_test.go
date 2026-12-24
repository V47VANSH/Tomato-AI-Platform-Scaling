package api

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
)

// pretendTeams stands in for the control plane.
type pretendTeams struct {
	wish, caller string
	problem      *chat.Error
	wait         func()
}

func (teams *pretendTeams) CreateTestTeam(_ context.Context, wish []byte, callerAddress string) (string, *chat.Error) {
	if teams.wait != nil {
		teams.wait()
		return "a key", nil
	}
	teams.wish, teams.caller = string(wish), callerAddress
	if teams.problem != nil {
		return "", teams.problem
	}
	return "the new key", nil
}

func newWorldWithHooks(t *testing.T) (*world, *pretendTeams) {
	world, teams := newWorld(t), &pretendTeams{}
	if err := world.store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	world.server.AddTestHooks(TestHooks{Teams: teams, Route: "default"})
	return world, teams
}

func TestATestTeam(t *testing.T) {
	world, teams := newWorldWithHooks(t)
	log := readLog(t)
	response := world.send("POST", "/api/eval/team", `{"rpm": 5}`, "Authorization", "")
	if response.Code != http.StatusOK || response.Body.String() != `{"api_key":"the new key"}` || response.Header().Get("Cache-Control") != "no-store" {
		t.Errorf("got %d %s with %v", response.Code, response.Body, response.Header())
	}
	if teams.wish != `{"rpm": 5}` || teams.caller != "192.0.2.1" { // the address of httptest
		t.Errorf("the control plane got %q from %q", teams.wish, teams.caller)
	}
	if strings.Contains(log.String(), "the new key") {
		t.Errorf("the key is in the log: %s", log)
	}
}

func TestATestTeamThatIsRefused(t *testing.T) {
	world, teams := newWorldWithHooks(t)
	teams.problem = chat.TooManyRequests("Enough.", time.Minute)
	response := world.send("POST", "/api/eval/team", "")
	expectError(t, response, http.StatusTooManyRequests, "rate_limit_exceeded", "Enough.")
	if response.Header().Get("Retry-After") != "60" {
		t.Errorf("the headers are %v", response.Header())
	}

	teams.wish = "untouched"
	expectError(t, world.send("POST", "/api/eval/team", strings.Repeat(" ", 1<<20+1)), http.StatusBadRequest, "invalid_request", "larger than 1 MB")
	if teams.wish != "untouched" {
		t.Error("a body that is too large was passed on")
	}
	teams.problem = nil
	if response := world.send("POST", "/api/eval/team", strings.Repeat(" ", 1<<20)); response.Code != http.StatusOK {
		t.Errorf("exactly 1 MB was refused: %s", response.Body)
	}
}

func TestOnlyFiftyTestTeamsAtOnce(t *testing.T) {
	world, teams := newWorldWithHooks(t)
	arrived, goOn, done := make(chan struct{}), make(chan struct{}), make(chan int)
	teams.wait = func() {
		arrived <- struct{}{}
		<-goOn
	}
	for range 50 {
		go func() { done <- world.send("POST", "/api/eval/team", "").Code }()
	}
	for range 50 {
		<-arrived
	}
	expectError(t, world.send("POST", "/api/eval/team", ""), http.StatusServiceUnavailable, "service_unavailable", "Too many test teams")
	close(goOn)
	for range 50 {
		if status := <-done; status != http.StatusOK {
			t.Errorf("one of the fifty got %d", status)
		}
	}
	teams.wait = nil
	if response := world.send("POST", "/api/eval/team", ""); response.Code != http.StatusOK {
		t.Errorf("the places were not given back: %d", response.Code)
	}
}

func TestTheNamesForTheChaosHeader(t *testing.T) {
	world, _ := newWorldWithHooks(t)
	if response := world.send("GET", "/api/eval/providers", "", "Authorization", ""); response.Code != http.StatusOK || response.Body.String() != `{"providers":["one","two"]}` {
		t.Errorf("got %d %s", response.Code, response.Body)
	}

	world.server.AddTestHooks(TestHooks{Route: "a route that does not exist"})
	if response := world.send("GET", "/api/eval/providers", ""); response.Body.String() != `{"providers":[]}` {
		t.Errorf("got %s", response.Body)
	}
}

func TestTheNamesBeforeThereAreSettings(t *testing.T) {
	world := newWorld(t)
	world.server = NewServer(config.NewStore(world, nil), pipeline.New(pipeline.Parts{PlacesPerModel: 1}), &pretendTraces{}, Limits{})
	world.server.AddTestHooks(TestHooks{Route: "default"})
	expectError(t, world.send("GET", "/api/eval/providers", ""), http.StatusServiceUnavailable, "service_unavailable", "starting")
}

// Nobody can find out that the hooks exist but are switched off.
func TestSwitchedOffHooksLookLikeNothing(t *testing.T) {
	world := newWorld(t)
	nothing := world.send("GET", "/api/anything", "")
	for _, response := range []*httptest.ResponseRecorder{world.send("POST", "/api/eval/team", "{}"), world.send("GET", "/api/eval/providers", "")} {
		if response.Code != http.StatusNotFound || response.Body.String() != nothing.Body.String() {
			t.Errorf("got %d %s", response.Code, response.Body)
		}
	}
}

func TestWhereACallComesFrom(t *testing.T) {
	const direct = "192.0.2.1"
	cases := []struct {
		name          string
		isBehindProxy bool
		forwarded     []string
		expected      string
	}{
		{"no proxy", false, nil, direct},
		{"no proxy, and the caller invents a header", false, []string{"203.0.113.7"}, direct},
		{"our proxy", true, []string{"203.0.113.7"}, "203.0.113.7"},
		{"our proxy, and the caller invents one before it", true, []string{"1.1.1.1, 203.0.113.7"}, "203.0.113.7"},
		{"the same as two headers", true, []string{"1.1.1.1", "203.0.113.7"}, "203.0.113.7"},
		{"IPv6", true, []string{"2001:db8::1"}, "2001:db8::1"},
		{"our proxy says nothing", true, nil, direct},
		{"nonsense", true, []string{"203.0.113.7, unknown"}, direct},
	}
	for _, testCase := range cases {
		request := httptest.NewRequest("POST", "/api/eval/team", nil)
		request.Header["X-Forwarded-For"] = testCase.forwarded
		if got := findCallerAddress(request, testCase.isBehindProxy); got != testCase.expected {
			t.Errorf("%s: got %q", testCase.name, got)
		}
	}
}
