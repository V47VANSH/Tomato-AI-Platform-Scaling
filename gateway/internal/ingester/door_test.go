package ingester

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/records"

	"encoding/json/jsontext"
)

func newDoor(t *testing.T) (*Door, *pretendDatabase) {
	t.Helper()
	client, _ := newRedis(t)
	database := newDatabase()
	return &Door{Token: "secret", IsReady: func() bool { return true }, Redis: client, Save: database.save}, database
}

func (door *Door) ask(t *testing.T, method, address, token, body string) *httptest.ResponseRecorder {
	t.Helper()
	request := httptest.NewRequestWithContext(t.Context(), method, address, strings.NewReader(body))
	if token != "" {
		request.Header.Set("Authorization", token)
	}
	response := httptest.NewRecorder()
	door.Handler().ServeHTTP(response, request)
	return response
}

func TestWhoMayAddToTheLedger(t *testing.T) {
	door, database := newDoor(t)
	const good = "Bearer secret"
	most := "[" + strings.Repeat("1,", records.MostAtOnce-1) + "1]"
	for _, testCase := range []struct {
		name, token, body string
		status            int
	}{
		{"no token", "", "[1]", 401},
		{"a wrong token", "Bearer secret2", "[1]", 401},
		{"the word is missing", "secret", "[1]", 401},
		{"no JSON", good, "[1", 400},
		{"no list", good, `{"a":1}`, 400},
		{"nothing in it", good, "[]", 400},
		{"one too many", good, "[1," + most[1:], 400},
		{"too long", good, `["` + strings.Repeat("x", largestDelivery) + `"]`, 400},
	} {
		if response := door.ask(t, "POST", records.LedgerAddress, testCase.token, testCase.body); response.Code != testCase.status {
			t.Errorf("%s: got %d", testCase.name, response.Code)
		}
	}
	if database.size() != 0 {
		t.Errorf("the ledger has %v", database.has)
	}
	if response := door.ask(t, "POST", records.LedgerAddress, good, most); response.Code != 200 || response.Body.String() != `{"new":1}` {
		t.Errorf("exactly as many as allowed: %d %s", response.Code, response.Body)
	}
	database.isAway = true
	if response := door.ask(t, "POST", records.LedgerAddress, good, "[2]"); response.Code != 503 {
		t.Errorf("without a database: %d", response.Code)
	}
}

// The two sides of this conversation are in different programs. Here they really talk to each other.
func TestAGatewayHandsOverItsJournal(t *testing.T) {
	door, database := newDoor(t)
	server := httptest.NewServer(door.Handler())
	defer server.Close()
	usage := []jsontext.Value{jsontext.Value(`{"a":1}`), jsontext.Value(`{"b":2}`)}
	if _, err := database.save(t.Context(), []string{`{"a":1}`}); err != nil {
		t.Fatal(err)
	}
	if added, err := journal.NewLedgerClient(server.URL, "secret").Add(t.Context(), usage); err != nil || added != 1 {
		t.Errorf("got %d and %v", added, err)
	}
	if _, err := journal.NewLedgerClient(server.URL, "wrong").Add(t.Context(), usage); err == nil {
		t.Error("a wrong token was accepted")
	}
}

func TestHealthAndReadiness(t *testing.T) {
	door, _ := newDoor(t)
	isReady := false
	door.IsReady = func() bool { return isReady }
	if health, ready := door.ask(t, "GET", "/health", "", ""), door.ask(t, "GET", "/ready", "", ""); health.Code != 200 || ready.Code != 503 {
		t.Errorf("before: %d and %d", health.Code, ready.Code)
	}
	isReady = true
	if ready := door.ask(t, "GET", "/ready", "", ""); ready.Code != http.StatusOK {
		t.Errorf("afterwards: %d", ready.Code)
	}
}
