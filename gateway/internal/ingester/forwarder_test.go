package ingester

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"slices"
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
	// Without a limit, one delivery that never ends would stop all later ones.
	if longest := forwarder.client.Timeout; longest <= 0 || longest > time.Minute {
		t.Errorf("a delivery may take %s", longest)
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
	for _, wrong := range [][2]string{{"collector:4318", ""}, {"http://a b", ""}, {"ftp://collector", ""}, {"http://collector", "hunter2"}, {"http://collector", "a=%zz"}} {
		if _, err := NewForwarder(wrong[0], wrong[1]); err == nil || strings.Contains(err.Error(), "hunter2") {
			t.Errorf("%v: %v", wrong, err)
		}
	}
}

func TestAnotherSystemThatIsAwayIsToldOnce(t *testing.T) {
	var log bytes.Buffer
	before := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&log, nil)))
	defer slog.SetDefault(before)

	// One for each package of traces. When the last one is taken, the one before is done.
	answers := []int{200, 299, 300, 500, 204, 204, 503, 503}
	asked := 0
	other := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, _ *http.Request) {
		response.WriteHeader(answers[asked])
		asked++
	}))
	defer other.Close()
	forwarder, err := NewForwarder(other.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	forwarder.waiting = make(chan []string) // without a line, each one is taken only after the one before was sent
	ctx, stop := context.WithCancel(t.Context())
	ended := make(chan struct{})
	go func() { forwarder.Run(ctx); close(ended) }()
	for range answers {
		forwarder.waiting <- []string{aTrace(t)}
	}
	stop()
	<-ended

	var told []string
	for line := range strings.Lines(log.String()) {
		told = append(told, strings.TrimSpace(line[strings.Index(line, "works="):]))
	}
	expected := []string{`works=false error="it answered with 300"`, "works=true error=<nil>", `works=false error="it answered with 503"`}
	if !slices.Equal(told, expected) {
		t.Errorf("the log says %q", told)
	}
}

func TestATraceThatNoProviderAnswered(t *testing.T) {
	body, err := asOTLP([]string{`{"request_id":"019b5a10-0000-7000-8000-0123456789ab","served_model":"a-model"}`})
	if err != nil {
		t.Fatal(err)
	}
	if text := string(body); strings.Contains(text, "gen_ai.provider.name") || !strings.Contains(text, `"status":{"code":1}`) {
		t.Errorf("got %s", text)
	}
	if _, err := asOTLP([]string{"the question"}); err == nil || strings.Contains(err.Error(), "the question") {
		t.Errorf("got %v", err)
	}
}
