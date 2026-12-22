package mockprovider

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

func requestFor(model string, stream bool) string {
	return fmt.Sprintf(`{"model": %q, "stream": %t, "messages": [%s]}`, model, stream, question)
}

func TestErrorsFromTheProvider(t *testing.T) {
	cases := []struct {
		model      string
		status     int
		code       string
		retryAfter string
	}{
		{"mock-error-429", http.StatusTooManyRequests, "rate_limit_exceeded", "1"},
		{"mock-error-500", http.StatusInternalServerError, "internal_error", ""},
	}

	for _, testCase := range cases {
		for _, stream := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s stream=%t", testCase.model, stream), func(t *testing.T) {
				answer := send(NewServer(noDelays), "POST", chatAddress, requestFor(testCase.model, stream))

				if answer.Code != testCase.status {
					t.Errorf("status is %d, expected %d", answer.Code, testCase.status)
				}
				if code := readAs[errorAnswer](t, answer).Error.Code; code != testCase.code {
					t.Errorf("code is %q, expected %q", code, testCase.code)
				}
				if retryAfter := answer.Header().Get("Retry-After"); retryAfter != testCase.retryAfter {
					t.Errorf("Retry-After is %q, expected %q", retryAfter, testCase.retryAfter)
				}
			})
		}
	}
}

func TestTimeoutIsSilentUntilTheCallerGivesUp(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, stop := context.WithTimeout(t.Context(), time.Minute)
		defer stop()
		recorder := httptest.NewRecorder()

		start := time.Now()
		request := httptest.NewRequestWithContext(ctx, http.MethodPost, chatAddress, strings.NewReader(requestFor("mock-timeout", false)))
		NewServer(noDelays).ServeHTTP(recorder, request)

		if waited := time.Since(start); waited != time.Minute {
			t.Errorf("it gave up after %s, expected 1m", waited)
		}
		if recorder.Body.Len() != 0 {
			t.Errorf("it said %q", recorder.Body)
		}
	})
}

// cutOff sends a request to a model that breaks midway, and returns what arrived before the break.
func cutOff(t *testing.T, body string) (recorder *httptest.ResponseRecorder) {
	t.Helper()
	recorder = httptest.NewRecorder()
	// recover catches a panic, like "except" in Python. Go's web server does the same and then cuts the connection.
	defer func() {
		if reason := recover(); reason != http.ErrAbortHandler {
			t.Errorf("expected the signal that cuts the connection, got %v", reason)
		}
	}()
	NewServer(noDelays).ServeHTTP(recorder, httptest.NewRequest("POST", chatAddress, strings.NewReader(body)))
	return recorder
}

func TestHalfOfAPlainAnswerArrives(t *testing.T) {
	log := captureLog(t)
	received := cutOff(t, requestFor("mock-breaks-midway", false)).Body.Bytes()

	if !strings.HasPrefix(string(received), `{"id":"chatcmpl-mock-`) {
		t.Errorf("not the start of an answer: %s", received)
	}
	if json.Valid(received) {
		t.Error("the whole answer arrived")
	}
	if log.Len() != 0 {
		t.Errorf("a planned break is not a problem to report: %s", log)
	}
}

func TestHalfOfAStreamArrives(t *testing.T) {
	log := captureLog(t)
	received := cutOff(t, requestFor("mock-breaks-midway", true)).Body.String()

	chunks, isComplete := readChunks(t, received)
	if len(chunks) != 4 || isComplete { // half of 9 words, rounded down
		t.Errorf("got %d chunks, complete: %v", len(chunks), isComplete)
	}
	if log.Len() != 0 {
		t.Errorf("a planned break is not a problem to report: %s", log)
	}
}
