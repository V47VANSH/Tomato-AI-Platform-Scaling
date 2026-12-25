package api

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

func (world *world) onlyTrace() records.Trace {
	world.t.Helper()
	if len(world.traces.all) != 1 {
		world.t.Fatalf("%d traces", len(world.traces.all))
	}
	return world.traces.all[0]
}

func codeOf(trace records.Trace) string {
	if trace.ErrorCode == nil {
		return ""
	}
	return *trace.ErrorCode
}

func TestTheTimesOfATrace(t *testing.T) {
	slowly := func(context.Context) error {
		time.Sleep(3 * time.Second)
		return nil
	}
	for _, body := range []string{question, strings.Replace(question, "{", `{"stream": true, `, 1)} {
		synctest.Test(t, func(t *testing.T) {
			world := newWorld(t)
			world.one.first = slowly
			world.ask(body, "X-Tomato-Session", "a session")
			trace := world.onlyTrace()
			if trace.TotalMs != 3000 || trace.OverheadMs != 0 || trace.StatusCode != 200 || codeOf(trace) != "" || *trace.SessionID != "a session" {
				t.Errorf("got %+v", trace)
			}
			isStream := body != question
			if trace.IsStream != isStream || (trace.FirstTokenMs != nil) != isStream || isStream && *trace.FirstTokenMs != 3000 {
				t.Errorf("got %+v", trace)
			}
		})
	}
}

// slowLimiter needs a second, and it is our own time.
type slowLimiter struct{ admitAll }

func (slowLimiter) Admit(context.Context, *config.Key, string, limits.Amount) (*limits.Admission, *limits.Refusal, error) {
	time.Sleep(time.Second)
	return &limits.Admission{}, nil, nil
}

// slowReader is a caller who needs two seconds for each piece. This time is neither ours nor the provider's.
type slowReader struct{ *httptest.ResponseRecorder }

func (reader slowReader) Write(data []byte) (int, error) {
	time.Sleep(2 * time.Second)
	return reader.ResponseRecorder.Write(data)
}

func TestTheTimeOfASlowCallerIsNotOurs(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.limiter = slowLimiter{}
		world.restart(Limits{Requests: 10, RequestsPerTeam: 10, BodyBytes: 1 << 20})
		request := httptest.NewRequestWithContext(t.Context(), http.MethodPost, "/v1/chat/completions", strings.NewReader(question))
		request.Header.Set("Authorization", "Bearer "+goodKey)
		world.server.Handler().ServeHTTP(slowReader{httptest.NewRecorder()}, request)
		if trace := world.onlyTrace(); trace.OverheadMs != 1000 || trace.TotalMs != 3000 {
			t.Errorf("%v of %v ms are ours", trace.OverheadMs, trace.TotalMs)
		}
	})
}

func TestWhatTheLogSaysAboutFindings(t *testing.T) {
	for _, testCase := range []struct {
		findings pipeline.Findings
		expected string
	}{
		{pipeline.Findings{}, "[]"},
		{pipeline.Findings{PersonalData: map[guardrails.Kind]int{}}, "[]"},
		{pipeline.Findings{PersonalData: map[guardrails.Kind]int{"PHONE": 2}}, "[personal_data map[PHONE:2]]"},
		{pipeline.Findings{BlockedTopic: "politics"}, "[blocked_topic politics]"},
		{pipeline.Findings{Repairs: 1}, "[repairs 1]"},
	} {
		exchange := &exchange{}
		exchange.noteFindings(testCase.findings)
		if got := fmt.Sprint(exchange.notes); got != testCase.expected {
			t.Errorf("got %s, expected %s", got, testCase.expected)
		}
	}
}

func TestALimitThatIsOnlyHalfKnownIsNotShown(t *testing.T) {
	number := 5
	for _, answer := range []pipeline.Answer{{}, {PerMinute: &number}, {PlacesLeft: &number}} {
		response := httptest.NewRecorder()
		(&exchange{response: response}).describeLimit(answer)
		if len(response.Header()) != 0 {
			t.Errorf("got %v", response.Header())
		}
	}
}

func TestTheTraceOfARefusal(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		for _, provider := range []*pretendProvider{world.one, world.two} {
			provider.first = func(context.Context) error {
				time.Sleep(time.Second)
				return &providers.Failure{Kind: providers.TimedOut}
			}
		}
		world.ask(question)
		trace := world.onlyTrace()
		if trace.StatusCode != http.StatusServiceUnavailable || codeOf(trace) != "all_providers_failed" || trace.TotalMs != 2000 || trace.OverheadMs != 0 || trace.FirstTokenMs != nil || trace.SessionID != nil {
			t.Errorf("got %+v", trace)
		}
	})
}

func TestAStreamThatEndsTooEarly(t *testing.T) {
	stream := strings.Replace(question, "{", `{"stream": true, `, 1)
	for _, testCase := range []struct {
		end    error
		status int
		code   string
	}{
		{&providers.Failure{Kind: providers.BrokenAnswer}, 200, "stream_broken"},
		{errors.New("our own mistake"), 200, "stream_broken"},
		{&providers.Failure{Kind: providers.CallerLeft}, 499, "caller_left"},
	} {
		world := newWorld(t)
		world.one.last = testCase.end
		world.ask(stream)
		if trace := world.onlyTrace(); trace.StatusCode != testCase.status || codeOf(trace) != testCase.code {
			t.Errorf("%v: got %d %q", testCase.end, trace.StatusCode, codeOf(trace))
		}
	}
}

// The status 200 has left before the policy found anything. So the reason comes as the last event, without [DONE].
func TestAStreamThatAPolicyStops(t *testing.T) {
	world := newWorld(t)
	world.groups = []config.GuardrailGroupDocument{{ID: "group", Name: "words", Checks: []config.CheckDocument{
		{Kind: "words", WhenFound: "refuse", IfItFails: "refuse", Patterns: []string{"works"}},
	}}}
	world.policies = []config.PolicyDocument{{ID: "policy", Name: "No promises", GroupID: "group", IsForAll: true, Places: []string{"answer"}}}

	response := world.ask(strings.Replace(question, "{", `{"stream": true, `, 1))
	text := response.Body.String()
	if !strings.Contains(text, `"code":"guardrail_refused"`) || strings.Contains(text, "works") || strings.Contains(text, "[DONE]") {
		t.Errorf("the caller got %s", text)
	}
	if trace := world.onlyTrace(); trace.StatusCode != http.StatusOK || codeOf(trace) != "guardrail_refused" {
		t.Errorf("the trace has %d %q", trace.StatusCode, codeOf(trace))
	}
}

// deaf is a connection that nobody reads from.
type deaf struct{ *httptest.ResponseRecorder }

func (deaf) Write([]byte) (int, error) { return 0, errors.New("the connection is closed") }

func TestAnAnswerThatNobodyReceives(t *testing.T) {
	world := newWorld(t)
	request := httptest.NewRequestWithContext(t.Context(), http.MethodPost, "/v1/chat/completions", strings.NewReader(question))
	request.Header.Set("Authorization", "Bearer "+goodKey)
	world.server.Handler().ServeHTTP(deaf{httptest.NewRecorder()}, request)
	if trace := world.onlyTrace(); trace.StatusCode != 499 || codeOf(trace) != "caller_left" {
		t.Errorf("got %d %q", trace.StatusCode, codeOf(trace))
	}
}

// Such a request has no team, or was refused to save work. It is in the log only.
func TestRequestsWithoutATrace(t *testing.T) {
	world := newWorld(t)
	world.ask("{")
	world.ask(question, "Authorization", "Bearer wrong")
	world.restart(Limits{})
	world.ask(question)
	if len(world.traces.all) != 0 {
		t.Errorf("got %+v", world.traces.all)
	}
}
