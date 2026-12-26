package providers

import (
	"errors"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// These tests are about the connection. What the pieces of an answer mean is tested in internal/anthropic.

const (
	started = `{"type":"message_start","message":{"id":"msg_1","model":"some-model","usage":{"input_tokens":5,"output_tokens":1}}}`
	opened  = `{"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}`
	spoken  = `{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hello"}}`
	closed  = `{"type":"content_block_stop","index":0}`
	counted = `{"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":2}}`
	stopped = `{"type":"message_stop"}`
)

func connectAnthropic(connection *pretendConnection, key string) *AnthropicFormat {
	account := Account{Name: "groq", BaseURL: "https://provider.example/v1", Key: key}
	return NewAnthropicFormat(account, &http.Client{Transport: connection}, AnthropicTimeLimits)
}

func TestAnAnswerInTheFormatOfAnthropic(t *testing.T) {
	connection := saying("event: message_start\n" + events(started, `{"type":"ping"}`, opened, spoken, spoken, closed, counted, stopped))
	stream, err := connectAnthropic(connection, "invented-key").Stream(t.Context(), question(t))
	if err != nil {
		t.Fatal(err)
	}
	answer, _ := readAll(t, stream)
	if answer.text != "HelloHello" || answer.finish != "stop" || answer.usage.PromptTokens != 5 || answer.usage.CompletionTokens != 2 {
		t.Errorf("got %+v", answer)
	}
	header := connection.asked.Header
	if connection.asked.URL.String() != "https://provider.example/v1/messages" || header.Get("X-Api-Key") != "invented-key" || header.Get("Anthropic-Version") != formatVersion {
		t.Errorf("asked %s with %v", connection.asked.URL, header)
	}
}

// We wait for the first sign of life before the caller gets anything. What came until then is the name of the tool here, and must
// not be lost.
func TestAnAnswerOfAnthropicThatBeginsWithATool(t *testing.T) {
	const (
		called    = `{"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"call_1","name":"find_order","input":{}}}`
		arguments = `{"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\"id\": 7}"}}`
	)
	stream, err := connectAnthropic(saying(events(started, called, arguments, closed, counted, stopped)), "k").Stream(t.Context(), question(t))
	if err != nil {
		t.Fatal(err)
	}
	answer, _ := readAll(t, stream)
	if len(answer.tools) != 1 || answer.tools[0].Name != "find_order" || answer.tools[0].Arguments != `{"id": 7}` {
		t.Errorf("got %+v", answer.tools)
	}
}

func TestHeadersForAnthropic(t *testing.T) {
	request := question(t)
	request.Original = &chat.Original{Headers: map[string]string{"Anthropic-Version": "of the caller", "Anthropic-Beta": "new"}}
	headers := connectAnthropic(nil, "").headersFor(request)
	if headers["Anthropic-Version"] != "of the caller" || headers["Anthropic-Beta"] != "new" {
		t.Errorf("the caller's own headers do not count: %v", headers)
	}
	if _, hasKey := headers["X-Api-Key"]; hasKey {
		t.Error("an empty key is sent")
	}
}

// Whatever breaks, it must never look like a finished answer.
func TestAnswersOfAnthropicThatBreak(t *testing.T) {
	told := func(kind string) string { return `{"type":"error","error":{"type":"` + kind + `","message":"Sorry."}}` }
	reset := part{err: errors.New("reset")}
	for name, test := range map[string]struct {
		parts       []part
		isLate      bool // some of the answer was there already
		kind        FailureKind
		explanation string
	}{
		"nothing comes":         {nil, false, BrokenAnswer, ""},
		"it ends too early":     {[]part{{text: events(started, opened, spoken)}}, true, BrokenAnswer, ""},
		"the connection breaks": {[]part{{text: events(started, opened, spoken)}, reset}, true, BrokenAnswer, ""},
		"it breaks at once":     {[]part{reset}, false, BrokenAnswer, ""},
		"it is no JSON":         {[]part{{text: events("<html>")}}, false, BrokenAnswer, ""},
		"it is overloaded":      {[]part{{text: events(told("overloaded_error"))}}, false, ServerError, "Sorry."},
		"too many in between":   {[]part{{text: events(started, opened, spoken, told("rate_limit_error"))}}, true, RateLimited, "Sorry."},
	} {
		t.Run(name, func(t *testing.T) {
			stream, err := connectAnthropic(&pretendConnection{parts: test.parts}, "k").Stream(t.Context(), question(t))
			if (err == nil) != test.isLate {
				t.Fatalf("the beginning says %v", err)
			}
			if test.isLate {
				var answer received
				if answer, err = readAll(t, stream); answer.text != "Hello" || answer.usage.CompletionTokens != 0 {
					t.Errorf("got %+v", answer)
				}
			}
			if failure := expectFailure(t, err, test.kind); failure.Explanation != test.explanation {
				t.Errorf("it explains %q", failure.Explanation)
			}
		})
	}
}

func TestCountingTokensAtAnthropic(t *testing.T) {
	connection := saying(`{"input_tokens":12}`)
	count, err := connectAnthropic(connection, "k").CountTokens(t.Context(), question(t))
	if err != nil || count != 12 || !strings.HasSuffix(connection.asked.URL.Path, "/messages/count_tokens") {
		t.Errorf("got %d, %v from %s", count, err, connection.asked.URL)
	}
	for name, test := range map[string]struct {
		connection *pretendConnection
		kind       FailureKind
	}{
		"nobody is there": {&pretendConnection{fails: errors.New("refused")}, Unreachable},
		"it breaks off":   {saying(`{"input_`), BrokenAnswer},
	} {
		t.Run(name, func(t *testing.T) {
			_, err := connectAnthropic(test.connection, "k").CountTokens(t.Context(), question(t))
			expectFailure(t, err, test.kind)
		})
	}
	request := question(t)
	request.Original = &chat.Original{Body: []byte(`{"half":`)} // nobody can write this question
	_, err = connectAnthropic(connection, "k").CountTokens(t.Context(), request)
	expectFailure(t, err, CallersMistake)
	_, err = connectAnthropic(connection, "k").Stream(t.Context(), request)
	expectFailure(t, err, CallersMistake)
}

// These models may think for a long time, as long as signs of life arrive.
func TestHowLongAnthropicMayTake(t *testing.T) {
	word, sign := part{text: events(started, opened, spoken)}, part{wait: 50 * time.Second, text: events(`{"type":"ping"}`)}
	for name, test := range map[string]struct {
		parts []part
		takes time.Duration
		kind  FailureKind
	}{
		"no first word":            {[]part{{wait: time.Hour}}, 20 * time.Second, TooSlow},
		"silence in the middle":    {[]part{word, {wait: time.Hour}}, time.Minute, TimedOut},
		"it lives, but never ends": {[]part{word, sign, sign, sign, sign, sign, sign}, 4 * time.Minute, TimedOut},
	} {
		synctest.Test(t, func(t *testing.T) {
			begin := time.Now()
			stream, err := connectAnthropic(&pretendConnection{parts: test.parts}, "k").Stream(t.Context(), question(t))
			if err == nil {
				_, err = readAll(t, stream)
			}
			if took := time.Since(begin); took != test.takes {
				t.Errorf("%s: it took %s", name, took)
			}
			expectFailure(t, err, test.kind)
		})
	}
}
