package api

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

func TestAWholeAnswer(t *testing.T) {
	response := newWorld(t).ask(question)

	expected := `{"id":"1","object":"chat.completion","created":5,"model":"model-one","choices":[{"index":0,"message":{"role":"assistant","content":"Itworks"},"finish_reason":""}],"usage":{"prompt_tokens":9,"completion_tokens":2,"total_tokens":11}}`
	if response.Code != http.StatusOK || response.Body.String() != expected {
		t.Errorf("got %d %s", response.Code, response.Body)
	}
	for name, value := range map[string]string{
		"Content-Type": "application/json", "X-Tomato-Provider": "one", "X-Tomato-Model": "model-one",
		"X-Tomato-Fallback-Count": "0", "X-Tomato-Cache": "bypass",
	} {
		if got := response.Header().Get(name); got != value {
			t.Errorf("%s is %q, expected %q", name, got, value)
		}
	}
}

func TestAStreamedAnswer(t *testing.T) {
	const words = `data: {"id":"1","object":"chat.completion.chunk","created":5,"model":"model-one","choices":[{"index":0,"delta":{"content":"It"},"finish_reason":null}]}

data: {"id":"1","object":"chat.completion.chunk","created":5,"model":"model-one","choices":[{"index":0,"delta":{"content":"works"},"finish_reason":null}]}

`
	const usage = `data: {"id":"1","object":"chat.completion.chunk","created":5,"model":"model-one","choices":[],"usage":{"prompt_tokens":9,"completion_tokens":2,"total_tokens":11}}

`
	const end = "data: [DONE]\n\n"
	streamed := strings.Replace(question, "{", `{"stream": true, `, 1)
	withUsage := strings.Replace(streamed, "{", `{"stream_options": {"include_usage": true}, `, 1)

	for body, expected := range map[string]string{streamed: words + end, withUsage: words + usage + end} {
		response := newWorld(t).ask(body)
		if response.Code != http.StatusOK || response.Body.String() != expected {
			t.Errorf("%s:\ngot %d %s", body, response.Code, response.Body)
		}
		if response.Header().Get("Content-Type") != "text/event-stream" || response.Header().Get("X-Tomato-Provider") != "one" || !response.Flushed {
			t.Errorf("the headers are %v", response.Header())
		}
	}
}

func TestAnotherProviderTakesOver(t *testing.T) {
	response := newWorld(t).ask(question, "X-Tomato-Chaos", "fail-provider=one")
	if response.Code != http.StatusOK || response.Header().Get("X-Tomato-Provider") != "two" || response.Header().Get("X-Tomato-Fallback-Count") != "1" {
		t.Errorf("got %d with %v", response.Code, response.Header())
	}
}

func TestAStreamThatBreaksOff(t *testing.T) {
	world := newWorld(t)
	world.one.last = &providers.Failure{Kind: providers.BrokenAnswer, Provider: "one"}
	response := world.ask(strings.Replace(question, "{", `{"stream": true, `, 1))

	events := strings.Split(strings.TrimSpace(response.Body.String()), "\n\n")
	if len(events) != 3 || !strings.HasPrefix(events[2], `data: {"error":{"message":"The provider broke off`) {
		t.Errorf("got %q", events)
	}
}

func TestTheTimesAreTold(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.one.first = func(context.Context) error { time.Sleep(1500 * time.Millisecond); return nil }
		response := world.ask(question)
		if timing := response.Header().Get("Server-Timing"); timing != "gateway;dur=0.0, provider;dur=1500.0" {
			t.Errorf("got %q", timing)
		}
	})
}

func TestRequestsThatAreRefused(t *testing.T) {
	cases := []struct {
		name, body string
		headers    []string
		status     int
		code       string
		words      string
	}{
		{"no key", question, []string{"Authorization", ""}, 401, "invalid_api_key", "API key"},
		{"bad chaos header", question, []string{"X-Tomato-Chaos", "groq"}, 400, "invalid_request", "X-Tomato-Chaos"},
		{"long session", question, []string{"X-Tomato-Session", strings.Repeat("a", 129)}, 400, "invalid_request", "128"},
		{"no JSON", "hello", nil, 400, "invalid_request", "not valid JSON"},
		{"no messages", `{"model": "auto"}`, nil, 400, "invalid_request", "messages"},
	}
	for _, testCase := range cases {
		expectError(t, newWorld(t).ask(testCase.body, testCase.headers...), testCase.status, testCase.code, testCase.words)
	}
	if response := newWorld(t).ask(question, "X-Tomato-Session", strings.Repeat("a", 128)); response.Code != http.StatusOK {
		t.Errorf("a session of exactly 128 characters: %d", response.Code)
	}
}

func TestTheProvidersRefusalReachesTheCaller(t *testing.T) {
	world := newWorld(t)
	world.one.first = func(context.Context) error {
		return &providers.Failure{Kind: providers.CallersMistake, Provider: "one", Explanation: "Too many pictures."}
	}
	expectError(t, world.ask(question), 400, "invalid_request", "Too many pictures.")
}

func TestASessionStaysWithItsModel(t *testing.T) {
	world := newWorld(t)
	modelsFor := func(headers ...string) int {
		seen := map[string]bool{}
		for range 40 {
			response := world.ask(strings.Replace(question, "auto", "shared-by-weight", 1), headers...)
			seen[response.Header().Get("X-Tomato-Model")] = true
		}
		return len(seen)
	}
	if count := modelsFor("X-Tomato-Session", "a conversation"); count != 1 {
		t.Errorf("one conversation went to %d models", count)
	}
	// Without a name, each request is a conversation of its own. 40 of them all go to one model once in 10^12 runs.
	if count := modelsFor(); count != 2 {
		t.Errorf("40 conversations went to %d models", count)
	}
}

func TestLargeBodies(t *testing.T) {
	world := newWorld(t)
	world.restart(Limits{Requests: 10, RequestsPerTeam: 10, BodyBytes: 2 * largestBody})
	start := `{"model":"auto","messages":[{"role":"user","content":"`
	end := `"}]}`
	exactly := start + strings.Repeat("a", largestBody-len(start)-len(end)) + end

	if response := world.ask(exactly); response.Code != http.StatusOK {
		t.Errorf("exactly 10 MB: %d %s", response.Code, response.Body)
	}
	expectError(t, world.ask(exactly+" "), 400, "invalid_request", "larger than 10 MB")
}

func TestABodyThatDoesNotArrive(t *testing.T) {
	broken := io.MultiReader(strings.NewReader(question), errorReader{})
	request := httptest.NewRequestWithContext(t.Context(), "POST", "/v1/chat/completions", broken)
	request.Header.Set("Authorization", "Bearer "+goodKey)
	world := newWorld(t)
	world.restart(Limits{Requests: 1, RequestsPerTeam: 1, BodyBytes: largestBody})
	expectError(t, world.sendRequest(request), 400, "invalid_request", "did not arrive")
}

type errorReader struct{}

func (errorReader) Read([]byte) (int, error) { return 0, errors.New("the connection is gone") }

func TestAFullGateway(t *testing.T) {
	size := int64(len(question))
	cases := []struct {
		name   string
		limits Limits
		words  string
	}{
		{"no place", Limits{Requests: 1, RequestsPerTeam: 9, BodyBytes: 9 * size}, "The gateway is full"},
		{"the team has no place", Limits{Requests: 9, RequestsPerTeam: 1, BodyBytes: 9 * size}, "Your team has too many"},
		{"no memory", Limits{Requests: 9, RequestsPerTeam: 9, BodyBytes: 2*size - 1}, "The gateway is full"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			world := newWorld(t)
			world.restart(testCase.limits)
			letGo := world.holdOne()
			response := world.ask(question)
			expectError(t, response, 503, "service_unavailable", testCase.words)
			if response.Header().Get("Retry-After") != "1" {
				t.Errorf("Retry-After is %q", response.Header().Get("Retry-After"))
			}
			letGo()
			if response := world.ask(question); response.Code != http.StatusOK {
				t.Errorf("after the first has finished: %d %s", response.Code, response.Body)
			}
		})
	}
}

func TestLiveRequestsGoBeforeEvaluations(t *testing.T) {
	world := newWorld(t)
	world.restart(Limits{Requests: 7, RequestsPerTeam: 9, BodyBytes: 1 << 20}) // so there is one place for evaluations
	evaluation := "Bearer " + passForAnEvaluation()
	arrived, goOn, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	world.one.first = func(context.Context) error {
		close(arrived)
		<-goOn
		return nil
	}
	go func() {
		defer close(done)
		world.ask(question, "Authorization", evaluation)
	}()
	<-arrived
	world.one.first = nil
	expectError(t, world.ask(question, "Authorization", evaluation), 503, "service_unavailable", "Live requests go first")
	if response := world.ask(question); response.Code != http.StatusOK {
		t.Errorf("a live request got %d", response.Code)
	}
	close(goOn)
	<-done
	response := world.ask(question, "Authorization", evaluation)
	if response.Code != http.StatusOK || response.Header().Get("X-Tomato-Cost-Micro-Inr") == "" {
		t.Errorf("the next evaluation got %d with %v", response.Code, response.Header())
	}
}

// Someone who does not say how long the body is counts with the most, so nobody can get around the limit.
func TestABodyOfUnknownLengthCountsWithTheMost(t *testing.T) {
	for _, testCase := range []struct {
		memory int64
		status int
	}{{largestBody, 200}, {largestBody - 1, 503}} {
		world := newWorld(t)
		world.restart(Limits{Requests: 1, RequestsPerTeam: 1, BodyBytes: testCase.memory})
		request := httptest.NewRequestWithContext(t.Context(), "POST", "/v1/chat/completions", io.MultiReader(strings.NewReader(question)))
		request.Header.Set("Authorization", "Bearer "+goodKey)
		if response := world.sendRequest(request); request.ContentLength != -1 || response.Code != testCase.status {
			t.Errorf("with %d bytes: %d", testCase.memory, response.Code)
		}
	}
}

func TestTheLogLine(t *testing.T) {
	log := readLog(t)
	response := newWorld(t).ask(question, "X-Tomato-Chaos", "fail-provider=one")

	line := log.String()
	id := response.Header().Get("X-Request-Id")
	for _, part := range []string{
		`"request_id":"` + id + `"`, `"address":"POST /v1/chat/completions"`, `"status":200`, `"team_id":"the-team"`, `"key_id":"the-key"`,
		`"attempts":["model-one chaos 0 ms","model-two answered 0 ms"]`, `"prompt_tokens":9`, `"completion_tokens":2`, `"level":"INFO"`,
	} {
		if !strings.Contains(line, part) {
			t.Errorf("the line does not contain %s:\n%s", part, line)
		}
	}
	if !regexp.MustCompile(`^[0-9a-f-]{36}$`).MatchString(id) {
		t.Errorf("the id is %q", id)
	}
	for _, secret := range []string{"98765", goodKey, "Itworks"} {
		if strings.Contains(line, secret) {
			t.Errorf("%q is in the log", secret)
		}
	}
}

func TestTheLogLineOfAPersonWithAPass(t *testing.T) {
	log, pass := readLog(t), passOfAsha()
	if response := newWorld(t).ask(question, "Authorization", "Bearer "+pass); response.Code != http.StatusOK {
		t.Fatalf("got %d %s", response.Code, response.Body)
	}
	line := log.String()
	if !strings.Contains(line, `"team_id":"the-team","person_id":"asha"`) || strings.Contains(line, "key_id") {
		t.Errorf("the line does not say who asked:\n%s", line)
	}
	if signature := pass[strings.LastIndex(pass, "."):]; strings.Contains(line, signature) {
		t.Error("the pass is in the log")
	}
}

func TestTheReasonOfABreakIsLogged(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	world.one.last = &providers.Failure{Kind: providers.BrokenAnswer, Provider: "one"}
	world.ask(strings.Replace(question, "{", `{"stream": true, `, 1))
	if !strings.Contains(log.String(), `"broke_off":"one: broken_answer"`) {
		t.Error(log)
	}
}

// Limits, with the real rules and a small Redis.

func TestTheLimitIsTold(t *testing.T) {
	world := newWorld(t)
	world.perMinute = new(2)
	world.useRealLimits()
	for _, left := range []string{"1", "0"} {
		response := world.ask(question)
		if header := response.Header(); response.Code != http.StatusOK || header.Get("X-RateLimit-Limit-Requests") != "2" || header.Get("X-RateLimit-Remaining-Requests") != left {
			t.Errorf("got %d with %v", response.Code, header)
		}
	}
	response := world.ask(question)
	expectError(t, response, http.StatusTooManyRequests, "rate_limit_exceeded", "2 requests a minute")
	if header := response.Header(); header.Get("Retry-After") != "60" || header.Get("X-RateLimit-Limit-Requests") != "2" || header.Get("X-RateLimit-Remaining-Requests") != "0" {
		t.Errorf("got %v", header)
	}
}

func TestABudgetIsCountedForWholeAndStreamedAnswers(t *testing.T) {
	for _, body := range []string{question, strings.Replace(question, "{", `{"stream": true, `, 1)} {
		world := newWorld(t)
		world.team.Budgets = []config.BudgetDocument{{Period: "total", Tokens: new(int64(22))}} // two answers with 11 tokens
		world.useRealLimits()
		for range 2 {
			if response := world.ask(body); response.Code != http.StatusOK {
				t.Errorf("got %d %s", response.Code, response.Body)
			}
		}
		response := world.ask(body)
		expectError(t, response, http.StatusTooManyRequests, "budget_exceeded", "22 tokens")
		if header := response.Header(); header.Get("Retry-After") != "" || header.Get("X-RateLimit-Limit-Requests") != "" {
			t.Errorf("got %v", header)
		}
	}
}

func TestWhatTheLogSaysAboutGuardrails(t *testing.T) {
	log := readLog(t)
	world := newWorld(t)
	world.team.BlockedTopics = []string{"politics"}
	world.ask(question)
	if !strings.Contains(log.String(), `"personal_data":{"PHONE":1}`) || strings.Contains(log.String(), "43210") {
		t.Errorf("got %s", log)
	}
	expectError(t, world.ask(strings.Replace(question, "My number", "Politics", 1)), http.StatusBadRequest, "blocked_topic", "politics")
	if !strings.Contains(log.String(), `"blocked_topic":"politics"`) {
		t.Errorf("got %s", log)
	}
	log.Reset()
	world.ask(`{"model": "auto", "messages": [{"role": "user", "content": "hi"}], "response_format": {"type": "json_object"}}`)
	if !strings.Contains(log.String(), `"error":"schema_validation_failed"`) || strings.Contains(log.String(), "personal_data") || strings.Contains(log.String(), "blocked_topic") {
		t.Errorf("got %s", log)
	}
}
