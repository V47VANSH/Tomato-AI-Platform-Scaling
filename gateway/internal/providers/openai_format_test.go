package providers

import (
	"context"
	"encoding/json/jsontext"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

const wholeAnswer = `{"id":"1","object":"chat.completion","created":1,"model":"m","choices":[{"index":0,"message":{"role":"assistant","content":"Hi"},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}`

func TestWhatTheProviderReceives(t *testing.T) {
	cases := []struct {
		name     string
		stream   bool
		options  *chat.StreamOptions
		expected string
	}{
		{"whole", false, nil, `{"model":"some-model","messages":[{"role":"user","content":"Hello"}],"seed":7}`},
		{"whole, though the caller sent stream options", false, &chat.StreamOptions{IncludeUsage: true},
			`{"model":"some-model","messages":[{"role":"user","content":"Hello"}],"seed":7}`},
		{"streamed", true, nil,
			`{"model":"some-model","messages":[{"role":"user","content":"Hello"}],"stream":true,"stream_options":{"include_usage":true},"seed":7}`},
		{"streamed, with an option we do not know", true, &chat.StreamOptions{Unknown: jsontext.Value(`{"new":1}`)},
			`{"model":"some-model","messages":[{"role":"user","content":"Hello"}],"stream":true,"stream_options":{"include_usage":true,"new":1},"seed":7}`},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			connection := saying(wholeAnswer)
			request := question(t)
			request.Stream = !testCase.stream // the method decides, not the field
			request.StreamOptions = testCase.options
			request.Tomato = &chat.Extension{}

			if testCase.stream {
				_, _ = connect(connection).Stream(t.Context(), request)
			} else {
				_, _ = connect(connection).Complete(t.Context(), request)
			}

			if connection.askedBody != testCase.expected {
				t.Errorf("sent     %s\nexpected %s", connection.askedBody, testCase.expected)
			}
			if sent := connection.asked; sent.Method != "POST" || sent.URL.String() != "https://provider.example/v1/chat/completions" {
				t.Errorf("sent %s to %s", sent.Method, sent.URL)
			}
			header := connection.asked.Header
			if header.Get("Authorization") != "Bearer invented-key" || header.Get("Content-Type") != "application/json" {
				t.Errorf("the headers are %v", header)
			}
			if request.Tomato == nil || (testCase.options != nil && request.StreamOptions.IncludeUsage != testCase.options.IncludeUsage) {
				t.Error("the caller's own request was changed")
			}
		})
	}
}

// A model on our own computers may need no key.
func TestWithoutAKeyNoKeyIsSent(t *testing.T) {
	connection := saying(wholeAnswer)
	provider := NewOpenAIFormat("local", "http://localhost", "", &http.Client{Transport: connection}, DefaultTimeLimits)
	if _, err := provider.Complete(t.Context(), question(t)); err != nil {
		t.Fatal(err)
	}
	if _, isSent := connection.asked.Header["Authorization"]; isSent {
		t.Error("an empty key was sent")
	}
	if provider.Name() != "local" {
		t.Errorf("its name is %q", provider.Name())
	}
}

func TestTimeLimits(t *testing.T) {
	const almost = time.Millisecond
	first, whole := DefaultTimeLimits.FirstWord, DefaultTimeLimits.Whole
	word, end := events(textPiece("Hi")), events(lastPiece, "[DONE]")

	cases := []struct {
		name       string
		stream     bool
		connection *pretendConnection
		takes      time.Duration
		kind       FailureKind // empty if it works
	}{
		{"whole answer, just in time", false, &pretendConnection{parts: []part{{wait: whole - almost, text: wholeAnswer}}}, whole - almost, ""},
		{"whole answer, too late", false, &pretendConnection{parts: []part{{wait: whole + almost, text: wholeAnswer}}}, whole, TimedOut},
		{"whole answer, no sign of life", false, &pretendConnection{untilHead: whole + almost}, whole, TimedOut},
		{"stream, first word just in time", true, &pretendConnection{parts: []part{{wait: first - almost, text: word}, {text: end}}}, first - almost, ""},
		{"stream, first word too late", true, &pretendConnection{parts: []part{{wait: first + almost, text: word}}}, first, TooSlow},
		{"stream, no sign of life", true, &pretendConnection{untilHead: first + almost}, first, TooSlow},
		{"stream, only an empty piece", true, &pretendConnection{parts: []part{{text: events(emptyPiece)}, {wait: first + almost}}}, first, TooSlow},
		{"stream, long pause after the first word", true, &pretendConnection{parts: []part{{text: word}, {wait: whole - almost, text: end}}}, whole - almost, ""},
		{"stream, does not end", true, &pretendConnection{parts: []part{{text: word}, {wait: whole + almost, text: end}}}, whole, TimedOut},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			// Inside synctest.Test the clock is a pretend one: it jumps ahead whenever everybody waits.
			synctest.Test(t, func(t *testing.T) {
				start := time.Now()
				err := askToTheEnd(t, t.Context(), testCase.connection, testCase.stream)
				if taken := time.Since(start); taken != testCase.takes {
					t.Errorf("it took %s, expected %s", taken, testCase.takes)
				}
				if testCase.kind != "" {
					expectFailure(t, err, testCase.kind)
				} else if err != nil {
					t.Error(err)
				}
			})
		})
	}
}

// askToTheEnd returns the first error of a request, or nil if a complete answer came.
func askToTheEnd(t *testing.T, ctx context.Context, connection *pretendConnection, stream bool) error {
	t.Helper()
	provider := connect(connection)
	if !stream {
		_, err := provider.Complete(ctx, question(t))
		return err
	}
	answer, err := provider.Stream(ctx, question(t))
	if err != nil {
		return err
	}
	if _, err := readAll(t, answer); err != io.EOF {
		return err
	}
	return nil
}

func TestWhenTheCallerLeaves(t *testing.T) {
	word := events(textPiece("Hi"))
	connections := map[string]func() *pretendConnection{
		"before the headers":    func() *pretendConnection { return &pretendConnection{untilHead: 5 * time.Second} },
		"before the first word": func() *pretendConnection { return &pretendConnection{parts: []part{{wait: 5 * time.Second}}} },
		"after the first word": func() *pretendConnection {
			return &pretendConnection{parts: []part{{text: word}, {wait: 5 * time.Second}}}
		},
	}
	for name, build := range connections {
		for _, stream := range []bool{false, true} {
			t.Run(name, func(t *testing.T) {
				synctest.Test(t, func(t *testing.T) {
					ctx, leave := context.WithCancel(t.Context())
					time.AfterFunc(time.Second, leave)
					start := time.Now()
					expectFailure(t, askToTheEnd(t, ctx, build(), stream), CallerLeft)
					if taken := time.Since(start); taken != time.Second {
						t.Errorf("it noticed after %s", taken)
					}
				})
			})
		}
	}
}

func TestBrokenConnections(t *testing.T) {
	broken := errors.New("connection reset")
	for name, err := range askBothWays(t, &pretendConnection{fails: broken}) {
		failure := expectFailure(t, err, Unreachable)
		if !errors.Is(failure, broken) || strings.Contains(failure.Error(), "provider.example") {
			t.Errorf("%s: the error is %q", name, failure)
		}
	}
	for name, err := range askBothWays(t, &pretendConnection{parts: []part{{text: `{"id":`}, {err: broken}}}) {
		if failure := expectFailure(t, err, BrokenAnswer); name == "whole" && !errors.Is(failure, broken) {
			t.Errorf("%s: the error is %q", name, failure)
		}
	}
}

func TestAnswersThatAreNone(t *testing.T) {
	cases := []struct {
		name, body string
		kind       FailureKind
		status     int
	}{
		{"nothing", ``, BrokenAnswer, 200},
		{"a web page", `<html>Please log in</html>`, BrokenAnswer, 200},
		{"no choices", `{"id":"1","choices":[]}`, BrokenAnswer, 200},
		{"an empty list", `[]`, BrokenAnswer, 200},
		{"a list without an error", `[{}]`, BrokenAnswer, 200},
		{"our request is wrong, with status 200", `{"error":{"message":"Bad","code":400}}`, CallersMistake, 400},
		{"an error with status 200", `{"error":{"message":"Busy","code":502}}`, ServerError, 502},
		{"too often, with status 200", `{"error":{"message":"Slow down","code":"429"}}`, RateLimited, 429},
		{"an error without a number", `{"error":{"message":"Oh no","code":"internal"}}`, ServerError, 0},
		{"an error with a number that is no status", `{"error":{"message":"Oh no","code":13}}`, ServerError, 13},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			_, err := connect(saying(testCase.body)).Complete(t.Context(), question(t))
			if failure := expectFailure(t, err, testCase.kind); failure.Status != testCase.status {
				t.Errorf("the status is %d, expected %d", failure.Status, testCase.status)
			}
		})
	}
}

func TestAnAddressThatIsNone(t *testing.T) {
	provider := NewOpenAIFormat("groq", "http://bad host", "", NewClient(), DefaultTimeLimits)
	_, err := provider.Complete(t.Context(), question(t))
	expectFailure(t, err, OurMistake)
}

func TestARequestThatCannotBeWritten(t *testing.T) {
	request := question(t)
	request.Unknown = jsontext.Value(`{"half":`)
	_, err := connect(saying(wholeAnswer)).Complete(t.Context(), request)
	expectFailure(t, err, CallersMistake)
}

// The explanation can repeat a part of the request, and this text is logged.
func TestAFailureInWords(t *testing.T) {
	cases := map[string]*Failure{
		"groq: too_slow":                             {Provider: "groq", Kind: TooSlow},
		"groq: server_error (status 500)":            {Provider: "groq", Kind: ServerError, Status: 500, Explanation: "secret"},
		"groq: broken_answer (status 200): it broke": {Provider: "groq", Kind: BrokenAnswer, Status: 200, Cause: errors.New("it broke")},
	}
	for expected, failure := range cases {
		if failure.Error() != expected {
			t.Errorf("got %q, expected %q", failure.Error(), expected)
		}
	}
}
