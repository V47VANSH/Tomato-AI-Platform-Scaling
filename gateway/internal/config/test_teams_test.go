package config

import (
	"bytes"
	"context"
	"io"
	"log/slog"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestATeamIsAskedForAndTheKeyComesBack(t *testing.T) {
	controlPlane := startControlPlane(t, func(response http.ResponseWriter, request *http.Request) {
		body, _ := io.ReadAll(request.Body)
		sent := []string{request.Method, request.URL.Path, request.Header.Get("Authorization"), request.Header.Get("X-Caller-Address"), string(body)}
		if got := strings.Join(sent, " | "); got != `POST | /internal/eval/team | Bearer our-token | 203.0.113.7 | {"rpm": 5}` {
			t.Errorf("we sent %s", got)
		}
		_, _ = response.Write([]byte(`{"api_key": "the new key"}`))
	})
	key, problem := controlPlane.CreateTestTeam(t.Context(), []byte(`{"rpm": 5}`), "203.0.113.7")
	if key != "the new key" || problem != nil {
		t.Errorf("got %q and %v", key, problem)
	}
}

func TestWhatTheEvaluatorIsToldAboutARefusal(t *testing.T) {
	unavailable := chat.Error{Status: 503, Code: "service_unavailable", Message: "Test teams cannot be created at the moment.", RetryAfter: 5 * time.Second}
	cases := []struct {
		name     string
		status   int
		body     string
		expected chat.Error
	}{
		{"a wrong field", 400, `{"message": "rpm: too small", "field": "rpm"}`, chat.Error{Status: 400, Code: "invalid_request", Message: "rpm: too small", Param: "rpm"}},
		{"no JSON", 400, `{"message": "The body: is no JSON", "field": null}`, chat.Error{Status: 400, Code: "invalid_request", Message: "The body: is no JSON"}},
		{"too many", 429, `{"message": "Enough for today.", "field": null}`, chat.Error{Status: 429, Code: "rate_limit_exceeded", Message: "Enough for today.", RetryAfter: time.Minute}},
		{"switched off there", 404, `{"detail": "Not Found"}`, *chat.NoSuchAddress()},
		{"our token is wrong", 401, `{"detail": "Unknown service"}`, unavailable},
		{"a fault", 500, `{"api_key": "SECRET"}`, unavailable},
		{"no key", 200, `{}`, unavailable},
		{"not readable", 200, `{"api_key": "SECRET`, unavailable},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			log := &bytes.Buffer{}
			before := slog.Default()
			slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
			defer slog.SetDefault(before)
			controlPlane := startControlPlane(t, func(response http.ResponseWriter, _ *http.Request) {
				response.Header().Set("Retry-After", "60")
				response.WriteHeader(testCase.status)
				_, _ = response.Write([]byte(testCase.body))
			})
			key, problem := controlPlane.CreateTestTeam(t.Context(), nil, "203.0.113.7")
			if key != "" || problem == nil || *problem != testCase.expected {
				t.Errorf("got %q and %+v", key, problem)
			}
			if isOurFault := testCase.expected == unavailable; isOurFault != (log.Len() > 0) || strings.Contains(log.String(), "SECRET") {
				t.Errorf("the log says %q", log)
			}
		})
	}
}

func TestNoTestTeamWithoutAControlPlane(t *testing.T) {
	broken := startControlPlane(t, func(response http.ResponseWriter, _ *http.Request) {
		response.Header().Set("Content-Length", "1000")
		_, _ = response.Write([]byte(`{"api_key": "half of an answer"}`))
	})
	for _, controlPlane := range []*ControlPlane{
		broken,
		NewControlPlane("http://127.0.0.1:1", "", http.DefaultClient),
		NewControlPlane("not an address\n", "", http.DefaultClient),
	} {
		if key, problem := controlPlane.CreateTestTeam(t.Context(), nil, "203.0.113.7"); key != "" || problem == nil || problem.Status != 503 {
			t.Errorf("got %q and %v", key, problem)
		}
	}
}

// silence is a control plane that never answers.
type silence struct{}

func (silence) RoundTrip(request *http.Request) (*http.Response, error) {
	<-request.Context().Done()
	return nil, request.Context().Err()
}

func TestASilentControlPlaneIsGivenUpAfterTenSeconds(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		begin := time.Now()
		controlPlane := NewControlPlane("http://control-plane", "", &http.Client{Transport: silence{}})
		_, problem := controlPlane.CreateTestTeam(context.Background(), nil, "203.0.113.7")
		if waited := time.Since(begin); problem == nil || waited != 10*time.Second {
			t.Errorf("got %v after %s", problem, waited)
		}
	})
}
