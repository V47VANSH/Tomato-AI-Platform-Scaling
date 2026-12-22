package providers

import (
	"errors"
	"fmt"
	"io"
	"reflect"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

const (
	pieceStart = `{"id":"1","object":"chat.completion.chunk","created":1,"model":"m",`
	emptyPiece = pieceStart + `"choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}]}`
	lastPiece  = pieceStart + `"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}`
	countPiece = pieceStart + `"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":4,"total_tokens":7}}`
)

func textPiece(text string) string {
	return fmt.Sprintf(pieceStart+`"choices":[{"index":0,"delta":{"content":%q},"finish_reason":null}]}`, text)
}

func toolPiece(fields string) string {
	return pieceStart + `"choices":[{"index":0,"delta":{"tool_calls":[{` + fields + `}]},"finish_reason":null}]}`
}

func readStream(t *testing.T, text string) (received, error) {
	t.Helper()
	stream, err := connect(saying(text)).Stream(t.Context(), question(t))
	if err != nil {
		return received{}, err
	}
	return readAll(t, stream)
}

func TestFormsOfAGoodStream(t *testing.T) {
	good := received{text: "Hello you", finish: "stop", usage: chat.Usage{PromptTokens: 3, CompletionTokens: 4, TotalTokens: 7}}
	hello, you := textPiece("Hello"), textPiece(" you")
	cases := map[string]string{
		"usual":                         events(hello, you, lastPiece, countPiece, "[DONE]"),
		"an empty piece first":          events(emptyPiece, hello, you, lastPiece, countPiece, "[DONE]"),
		"no space after data:":          strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), "data: ", "data:"),
		"Windows line ends":             strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), "\n", "\r\n"),
		"comments and other fields":     ": PROCESSING\n\nevent: message\nid: 5\nretry: 10\n" + events(hello, you, lastPiece, countPiece, "[DONE]"),
		"no [DONE] after the end":       events(hello, you, lastPiece, countPiece),
		"the end twice":                 events(hello, you, lastPiece, lastPiece, countPiece, "[DONE]"),
		"something after [DONE]":        events(hello, you, lastPiece, countPiece, "[DONE]", textPiece("more")),
		"the word error in the answer":  strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), `"model":"m"`, `"model":"m","error":null`),
		"the count in every piece":      strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), `"finish_reason":null}]`, `"finish_reason":null}],"usage":{"prompt_tokens":3,"completion_tokens":1,"total_tokens":4}`),
		"the count without a total":     strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), `,"total_tokens":7`, ``),
		"thinking counted in the total": strings.ReplaceAll(events(hello, you, lastPiece, countPiece, "[DONE]"), `"completion_tokens":4`, `"completion_tokens":1`),
	}
	for name, text := range cases {
		t.Run(name, func(t *testing.T) {
			all, err := readStream(t, text)
			if err != io.EOF {
				t.Fatalf("it stopped with %v", err)
			}
			if !reflect.DeepEqual(all, good) {
				t.Errorf("got      %+v\nexpected %+v", all, good)
			}
		})
	}
}

func TestStreamsThatBreak(t *testing.T) {
	hello := textPiece("Hello")
	const bareError = "[{\n  \"error\": {\n    \"code\": 503,\n    \"message\": \"Busy\"\n  }\n}\n]\n"
	cases := []struct {
		name, text string
		kind       FailureKind
		said       string // before it broke
	}{
		{"nothing at all", "", BrokenAnswer, ""},
		{"only [DONE]", events("[DONE]"), BrokenAnswer, ""},
		{"only a count", events(countPiece, "[DONE]"), BrokenAnswer, ""},
		{"closed in the middle", events(hello), BrokenAnswer, "Hello"},
		{"[DONE] in the middle", events(hello, "[DONE]"), BrokenAnswer, "Hello"},
		{"damaged piece", events(hello, `{"id":`, lastPiece, "[DONE]"), BrokenAnswer, "Hello"},
		{"bare error at the start", bareError, ServerError, ""},
		{"bare error in the middle", events(hello) + bareError, ServerError, "Hello"},
		{"bare JSON that is no error", events(hello) + "{\"note\": 1}\n", BrokenAnswer, "Hello"},
		{"error as a piece at the start", events(`{"error":{"message":"Slow down","code":429}}`), RateLimited, ""},
		{"error as a piece in the middle", events(hello, `{"id":"1","error":{"message":"Lost","code":"server_error"},"choices":[]}`), ServerError, "Hello"},
		{"a piece larger than our memory allows", events(hello, textPiece(strings.Repeat("x", longestLine))), BrokenAnswer, "Hello"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			all, err := readStream(t, testCase.text)
			expectFailure(t, err, testCase.kind)
			if all.text != testCase.said || all.usage.TotalTokens != 0 {
				t.Errorf("before it broke came %+v", all)
			}
		})
	}
}

// Before the first word, another provider can still take over. So Stream itself must report such a failure, not Next.
func TestAFailureBeforeTheFirstWordComesFromStream(t *testing.T) {
	for _, text := range []string{"", events(emptyPiece), events(emptyPiece, `{"error":{"code":500,"message":"Busy"}}`)} {
		if stream, err := connect(saying(text)).Stream(t.Context(), question(t)); err == nil {
			stream.Close()
			t.Errorf("%q: it claims to have a first word", text)
		}
	}
}

func TestWhatCountsAsAFirstWord(t *testing.T) {
	firsts := map[string]string{
		"a word":    textPiece("Hello"),
		"a thought": pieceStart + `"choices":[{"index":0,"delta":{"reasoning":"Hm"},"finish_reason":null}]}`,
		"a tool":    toolPiece(`"index":0,"id":"a","function":{"name":"f","arguments":""}`),
		"the end":   lastPiece,
	}
	for name, first := range firsts {
		stream, err := connect(&pretendConnection{parts: []part{{text: events(emptyPiece, first)}, {err: errors.New("later")}}}).
			Stream(t.Context(), question(t))
		if err != nil {
			t.Errorf("%s did not count: %v", name, err)
			continue
		}
		stream.Close()
		stream.Close() // twice is allowed
	}
}

func TestToolCallsInPieces(t *testing.T) {
	f, g := chat.CalledFunction{Name: "f", Arguments: `{"a":1}`}, chat.CalledFunction{Name: "g", Arguments: `{}`}
	cases := map[string]struct {
		pieces   []string
		expected []chat.CalledFunction
	}{
		"numbered, in pieces": {[]string{
			toolPiece(`"index":0,"id":"a","function":{"name":"f","arguments":""}`), toolPiece(`"index":0,"function":{"arguments":"{\"a\""}`),
			toolPiece(`"index":0,"function":{"arguments":":1}"}`), toolPiece(`"index":1,"id":"b","function":{"name":"g","arguments":"{}"}`)},
			[]chat.CalledFunction{f, g}},
		"without numbers": {[]string{
			toolPiece(`"id":"a","function":{"name":"f","arguments":"{\"a\""}`), toolPiece(`"function":{"arguments":":1}"}`),
			toolPiece(`"id":"b","function":{"name":"g","arguments":"{}"}`)},
			[]chat.CalledFunction{f, g}},
		"without numbers and ids": {[]string{
			toolPiece(`"function":{"name":"f","arguments":"{\"a\""}`), toolPiece(`"function":{"arguments":":1}"}`)},
			[]chat.CalledFunction{f}},
		"two in one piece": {[]string{
			toolPiece(`"id":"a","function":{"name":"f","arguments":"{\"a\":1}"}},{"id":"b","function":{"name":"g","arguments":"{}"}`)},
			[]chat.CalledFunction{f, g}},
	}
	for name, testCase := range cases {
		t.Run(name, func(t *testing.T) {
			all, err := readStream(t, events(append(testCase.pieces, lastPiece, "[DONE]")...))
			if err != io.EOF {
				t.Fatalf("it stopped with %v", err)
			}
			if !reflect.DeepEqual(all.tools, testCase.expected) || all.finish != "tool_calls" {
				t.Errorf("got %+v, ending with %q", all.tools, all.finish)
			}
		})
	}
}

func TestOtherEndingsAreLeftAlone(t *testing.T) {
	tool := toolPiece(`"index":0,"id":"a","function":{"name":"f","arguments":"{"}`)
	all, err := readStream(t, events(tool, strings.Replace(lastPiece, "stop", "length", 1), "[DONE]"))
	if err != io.EOF || all.finish != "length" {
		t.Errorf("it ends with %q and %v", all.finish, err)
	}
}

// With "n": 2 a caller asks for two answers at once. Each has an end of its own.
func TestTwoAnswersInOneStream(t *testing.T) {
	second := func(piece string) string { return strings.Replace(piece, `"index":0`, `"index":1`, 1) }
	hello := textPiece("Hello")

	stream, err := connect(saying(events(hello, second(hello), lastPiece, second(lastPiece), "[DONE]"))).Stream(t.Context(), question(t))
	if err != nil {
		t.Fatal(err)
	}
	defer stream.Close()
	ends := 0
	for {
		chunk, err := stream.Next()
		if err != nil {
			if err != io.EOF {
				t.Fatal(err)
			}
			break
		}
		for _, choice := range chunk.Choices {
			if choice.FinishReason != nil {
				ends++
			}
		}
	}
	if ends != 2 {
		t.Errorf("%d answers ended", ends)
	}

	// If only one of them ended, something is missing.
	_, err = readStream(t, events(hello, second(hello), lastPiece, "[DONE]"))
	expectFailure(t, err, BrokenAnswer)
}

// A provider that says [DONE] and then keeps the connection open must not cost us a goroutine for a minute. synctest
// fails if one is still waiting at the end, and the clock shows when it gave up.
func TestAFinishedStreamWaitsOnlyShortlyForItsEnd(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		start := time.Now()
		answer := events(textPiece("Hello"), lastPiece, "[DONE]")
		stream, err := connect(&pretendConnection{parts: []part{{text: answer}, {wait: time.Hour}}}).Stream(t.Context(), question(t))
		if err != nil {
			t.Fatal(err)
		}
		if _, err := readAll(t, stream); err != io.EOF { // it also closes the stream
			t.Fatal(err)
		}
		if waited := time.Since(start); waited != 0 {
			t.Errorf("closing took %s", waited)
		}
		<-stream.(*openAIStream).ctx.Done()
		if waited := time.Since(start); waited != longestGoodbye {
			t.Errorf("the connection was given up after %s", waited)
		}
	})
}
