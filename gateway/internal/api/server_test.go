package api

import (
	"context"
	"errors"
	"math"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

func TestTheListOfModels(t *testing.T) {
	world := newWorld(t)
	response := world.send("GET", "/v1/models", "")
	expected := `{"object":"list","data":[` +
		`{"id":"default","object":"model","created":0,"owned_by":"tomato"},` +
		`{"id":"model-one","object":"model","created":0,"owned_by":"one"},` +
		`{"id":"model-two","object":"model","created":0,"owned_by":"two"},` +
		`{"id":"ours","object":"model","created":0,"owned_by":"tomato"},` +
		`{"id":"shared-by-weight","object":"model","created":0,"owned_by":"tomato"}]}`
	if response.Code != http.StatusOK || response.Body.String() != expected {
		t.Errorf("got %d %s", response.Code, response.Body)
	}
	expectError(t, world.send("GET", "/v1/models", "", "Authorization", ""), 401, "invalid_api_key", "API key")
}

func TestHealthyAndReady(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	expect := func(address string, status int, words string) {
		t.Helper()
		if response := world.send("GET", address, "", "Authorization", ""); response.Code != status || !strings.Contains(response.Body.String(), words) {
			t.Errorf("%s: %d %s", address, response.Code, response.Body)
		}
	}
	expect("/health", 200, "ok")
	expect("/ready", 503, "no settings yet")
	if err := world.store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	log.Reset()
	expect("/ready", 200, "ready")
	expect("/health", 200, "ok")
	if strings.Count(log.String(), `"level":"DEBUG"`) != 2 {
		t.Errorf("these two would fill the log: %s", log)
	}
	world.server.StopAccepting()
	expect("/ready", 503, "stopping")
	expect("/health", 200, "ok")
	if response := world.ask(question); response.Code != http.StatusOK {
		t.Errorf("a request that still comes gets %d", response.Code)
	}
}

func TestUnknownAddresses(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	for _, address := range [][2]string{{"GET", "/"}, {"GET", "/v1/chat/completions"}, {"POST", "/v1/models"}, {"GET", "/tmt_secret"}} {
		expectError(t, world.send(address[0], address[1], ""), 404, "invalid_request", "nothing at this address")
	}
	if strings.Contains(log.String(), "tmt_secret") {
		t.Error("the log repeats what the caller typed")
	}
}

func TestACrashIsNobodyElsesProblem(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	world.one.first = func(context.Context) error { panic("a mistake of ours") }
	expectError(t, world.ask(question), 503, "service_unavailable", "on our side")
	if !strings.Contains(log.String(), "a mistake of ours") {
		t.Error("the log does not say what happened")
	}
	world.one.first = nil
	if response := world.ask(question); response.Code != http.StatusOK {
		t.Errorf("the next one gets %d", response.Code)
	}
}

func TestACrashAfterTheBeginningOnlyEndsTheAnswer(t *testing.T) {
	readLog(t)
	response := httptest.NewRecorder()
	follow("GET /", response, httptest.NewRequest("GET", "/", nil), func(exchange *exchange) {
		exchange.begin(http.StatusOK, "text/plain")
		panic("too late")
	})
	if response.Code != http.StatusOK || response.Body.Len() != 0 {
		t.Errorf("got %d %s", response.Code, response.Body)
	}
}

func TestRetryAfterIsRoundedUp(t *testing.T) {
	for wait, expected := range map[time.Duration]string{0: "", 1: "1", second: "1", second + 1: "2", 90 * second: "90"} {
		response := httptest.NewRecorder()
		newExchange(response, httptest.NewRequest("GET", "/", nil)).refuse(chat.Unavailable("", wait))
		if got := response.Header().Get("Retry-After"); got != expected {
			t.Errorf("%s: %q, expected %q", wait, got, expected)
		}
	}
}

func TestWhatIsNoJSON(t *testing.T) {
	readLog(t)
	response := httptest.NewRecorder()
	exchange := newExchange(response, httptest.NewRequest("GET", "/", nil))
	exchange.sendJSON(http.StatusOK, math.NaN())
	expectError(t, response, 503, "service_unavailable", "could not be prepared")
	if exchange.sendEventJSON(math.NaN()) {
		t.Error("it claims to have sent it")
	}
}

// slowConnection is a caller who does not read. It notes the time limits that we set.
type slowConnection struct {
	*httptest.ResponseRecorder
	limits     []time.Time // for writing
	readLimits []time.Time
	err        error
}

func (connection *slowConnection) SetReadDeadline(limit time.Time) error {
	connection.readLimits = append(connection.readLimits, limit)
	return nil
}

func (connection *slowConnection) SetWriteDeadline(limit time.Time) error {
	connection.limits = append(connection.limits, limit)
	return nil
}

func (connection *slowConnection) Write(data []byte) (int, error) {
	return len(data), connection.err
}

func TestEveryWriteHasALimitThatEndsWithIt(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		connection := &slowConnection{ResponseRecorder: httptest.NewRecorder()}
		exchange := newExchange(connection, httptest.NewRequest("GET", "/", nil))
		if !exchange.write([]byte("a")) {
			t.Error("it says that nothing was delivered")
		}
		expectLimit(t, connection.limits)
	})
}

func TestTheBodyHasALimitThatEndsWithIt(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		connection := &slowConnection{ResponseRecorder: httptest.NewRecorder()}
		request := httptest.NewRequest("POST", "/", strings.NewReader("hello"))
		if body, problem := readBody(newExchange(connection, request), largestBody); string(body) != "hello" || problem != nil {
			t.Errorf("got %q and %v", body, problem)
		}
		expectLimit(t, connection.readLimits)
	})
}

// expectLimit: thirty seconds first, and then none any more.
func expectLimit(t *testing.T, limits []time.Time) {
	t.Helper()
	if len(limits) != 2 || !limits[0].Equal(time.Now().Add(30*time.Second)) || !limits[1].IsZero() {
		t.Errorf("the limits were %v", limits)
	}
}

func TestACallerWhoIsGone(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	connection := &slowConnection{ResponseRecorder: httptest.NewRecorder(), err: errors.New("gone")}
	body := strings.Replace(question, "{", `{"stream": true, `, 1)
	request := httptest.NewRequestWithContext(t.Context(), "POST", "/v1/chat/completions", strings.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+goodKey)
	world.server.Handler().ServeHTTP(connection, request)
	if len(connection.limits) != 2 { // one write
		t.Errorf("we went on writing: %d limits", len(connection.limits))
	}
	if !strings.Contains(log.String(), `"not_delivered":"gone"`) {
		t.Error(log)
	}
}

var _ Settings = (*config.Store)(nil) // does not compile if the store no longer fits
