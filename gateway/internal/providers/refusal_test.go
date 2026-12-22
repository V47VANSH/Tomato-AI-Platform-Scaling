package providers

import (
	"net/http"
	"testing"
	"time"
)

func TestWhoseFaultAStatusIs(t *testing.T) {
	expected := map[int]FailureKind{
		302: OurMistake, 400: CallersMistake, 401: OurMistake, 402: OurMistake, 403: OurMistake, 404: OurMistake,
		408: ServerError, 413: CallersMistake, 422: CallersMistake, 429: RateLimited,
		499: OurMistake, 500: ServerError, 502: ServerError, 503: ServerError, 504: ServerError, 529: ServerError,
	}
	for status, kind := range expected {
		if got := kindOf(status, "Something about the request"); got != kind {
			t.Errorf("status %d is %q, expected %q", status, got, kind)
		}
	}
}

func TestRetryAfter(t *testing.T) {
	now := time.Date(2026, 10, 21, 7, 0, 0, 0, time.UTC)
	cases := map[string]time.Duration{
		"":                              0,
		"soon":                          0,
		"0":                             0,
		"-5":                            0,
		"30":                            30 * time.Second,
		"86400":                         24 * time.Hour,
		"86401":                         24 * time.Hour,
		"999999999999999":               24 * time.Hour,
		"Wed, 21 Oct 2026 07:28:00 GMT": 28 * time.Minute,
		"Wed, 21 Oct 2026 06:28:00 GMT": 0, // in the past
		"Wed, 21 Oct 2099 07:28:00 GMT": 24 * time.Hour,
	}
	for text, expected := range cases {
		header := http.Header{"Retry-After": {text}}
		if got := readRetryAfter(header, now); got != expected {
			t.Errorf("%q means %s, expected %s", text, got, expected)
		}
	}
}

func TestTheWaitReachesTheFailure(t *testing.T) {
	connection := &pretendConnection{status: 429, header: http.Header{"Retry-After": {"7"}}}
	for name, err := range askBothWays(t, connection) {
		if failure := expectFailure(t, err, RateLimited); failure.RetryAfter != 7*time.Second {
			t.Errorf("%s: it waits %s", name, failure.RetryAfter)
		}
	}
}
