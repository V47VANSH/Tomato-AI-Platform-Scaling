package mockprovider

import (
	"context"
	"errors"
	"fmt"
	"io"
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

// The tests below need a real connection, because they are about what happens to it.

func callOverNetwork(ctx context.Context, server *httptest.Server, body string) (*http.Response, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, server.URL+chatAddress, strings.NewReader(body))
	if err != nil {
		return nil, err
	}
	return server.Client().Do(request)
}

func TestTimeoutNoticesThatTheCallerLeft(t *testing.T) {
	server := httptest.NewServer(NewServer(noDelays))
	defer server.Close() // Close waits for open requests, so this test would hang if the caller's leaving went unnoticed

	ctx, stop := context.WithTimeout(t.Context(), 50*time.Millisecond)
	defer stop()
	response, err := callOverNetwork(ctx, server, requestFor("mock-timeout", false))

	if !errors.Is(err, context.DeadlineExceeded) {
		t.Errorf("expected the caller's own time limit, got %v", err)
	}
	if err == nil {
		response.Body.Close()
	}
}

func TestBreakingMidwayCutsTheConnection(t *testing.T) {
	server := httptest.NewServer(NewServer(noDelays))
	defer server.Close()

	for _, stream := range []bool{false, true} {
		t.Run(fmt.Sprintf("stream=%t", stream), func(t *testing.T) {
			response, err := callOverNetwork(t.Context(), server, requestFor("mock-breaks-midway", stream))
			if err != nil {
				t.Fatalf("the answer did not start: %v", err)
			}
			defer response.Body.Close()
			received, err := io.ReadAll(response.Body)

			if response.StatusCode != http.StatusOK {
				t.Errorf("status is %d. The break must come after a good start", response.StatusCode)
			}
			if !errors.Is(err, io.ErrUnexpectedEOF) {
				t.Errorf("expected a cut connection, got %v", err)
			}
			if len(received) == 0 {
				t.Error("nothing arrived before the break")
			}
			if stream {
				chunks, isComplete := readChunks(t, string(received))
				if len(chunks) != 4 || isComplete { // half of 9 words, rounded down
					t.Errorf("got %d chunks, complete: %v", len(chunks), isComplete)
				}
			}
		})
	}
}
