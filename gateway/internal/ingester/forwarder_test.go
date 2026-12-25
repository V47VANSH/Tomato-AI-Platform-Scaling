package ingester

import (
	"context"
	"encoding/json/v2"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/records"
)

func aTrace(t *testing.T) string {
	t.Helper()
	provider, model, code := "groq", "llama-3.3-70b", "stream_interrupted"
	line, err := records.Trace{
		RequestID: "019b5a10-0000-7000-8000-0123456789ab", TeamID: "team-7", ActorID: "person-9", Application: "support-chat",
		Kind: "chat", RequestedModel: "default", ServedProvider: &provider, ServedModel: &model, ErrorCode: &code,
		Labels: map[string]string{"customer": "label-3"}, InputTokens: 12, StatusCode: 200, TotalMs: 1500,
		Request: []byte(`{"messages":"the question"}`), Response: []byte(`"the answer"`), StartedAt: time.Unix(1000, 0),
	}.Line()
	if err != nil {
		t.Fatal(err)
	}
	return string(line)
}

func TestTracesGoToAnotherSystemWithoutTexts(t *testing.T) {
	arrived := make(chan string, 1)
	other := httptest.NewServer(http.HandlerFunc(func(_ http.ResponseWriter, request *http.Request) {
		body, _ := io.ReadAll(request.Body)
		arrived <- request.URL.Path + " " + request.Header.Get("X-Key") + " " + string(body)
	}))
	defer other.Close()
	forwarder, err := NewForwarder(other.URL+"/otlp/", "X-Key=a%20b, X-Other=c")
	if err != nil {
		t.Fatal(err)
	}
	go forwarder.Run(t.Context())
	saved := 0
	save := forwarder.After(func(_ context.Context, all []string) (int, error) { saved += len(all); return len(all), nil })
	if added, err := save(t.Context(), []string{aTrace(t)}); added != 1 || err != nil || saved != 1 {
		t.Fatalf("saved %d, answered %d and %v", saved, added, err)
	}

	got := <-arrived
	for _, expected := range []string{
		"/otlp/v1/traces a b ", `"traceId":"019b5a10000070008000` + `0123456789ab"`, `"spanId":"8000` + `0123456789ab"`,
		`"startTimeUnixNano":"1000000000000"`, `"endTimeUnixNano":"1001500000000"`, `"llama-3.3-70b"`, `"stream_interrupted"`, `"code":2`,
		`{"key":"gen_ai.usage.input_tokens","value":{"intValue":"12"}}`,
	} {
		if !strings.Contains(got, expected) {
			t.Errorf("%s is missing in %s", expected, got)
		}
	}
	for _, private := range []string{"the question", "the answer", "person-9", "label-3"} {
		if strings.Contains(got, private) {
			t.Errorf("%s was sent", private)
		}
	}
	var document map[string]any
	if err := json.Unmarshal([]byte(got[strings.Index(got, "{"):]), &document); err != nil {
		t.Error(err)
	}
}

func TestNobodyWaitsForTheOtherSystem(t *testing.T) {
	forwarder, err := NewForwarder("http://127.0.0.1:1", "")
	if err != nil {
		t.Fatal(err)
	}
	save := forwarder.After(func(_ context.Context, all []string) (int, error) { return len(all), nil })
	for range mostWaiting + 10 { // nobody takes them out of the line
		if _, err := save(t.Context(), []string{"{}"}); err != nil {
			t.Fatal(err)
		}
	}
	if len(forwarder.waiting) != mostWaiting {
		t.Errorf("%d wait", len(forwarder.waiting))
	}
	// What our own database did not take is not passed on: it comes again.
	forwarder.waiting = make(chan []string, 1)
	away := errors.New("away")
	failing := forwarder.After(func(context.Context, []string) (int, error) { return 0, away })
	if _, err := failing(t.Context(), []string{"{}"}); !errors.Is(err, away) || len(forwarder.waiting) != 0 {
		t.Errorf("got %v, and %d wait", err, len(forwarder.waiting))
	}
}

func TestTheSettingsOfTheOtherSystem(t *testing.T) {
	if forwarder, err := NewForwarder("", "X-Key=a"); forwarder != nil || err != nil {
		t.Errorf("got %v and %v", forwarder, err)
	}
	for _, wrong := range [][2]string{{"collector:4318", ""}, {"ftp://collector", ""}, {"http://collector", "hunter2"}, {"http://collector", "a=%zz"}} {
		if _, err := NewForwarder(wrong[0], wrong[1]); err == nil || strings.Contains(err.Error(), "hunter2") {
			t.Errorf("%v: %v", wrong, err)
		}
	}
}
