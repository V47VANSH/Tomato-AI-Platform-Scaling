package providers

import (
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// complete asks for a whole answer from a provider that streams these pieces.
func complete(t *testing.T, pieces ...string) (chat.Completion, error) {
	t.Helper()
	return askForWhole(t.Context(), connect(saying(events(append(pieces, "[DONE]")...))), question(t))
}

func choicePiece(fields string) string {
	return pieceStart + `"choices":[{` + fields + `}]}`
}

func TestAWholeAnswerFromPieces(t *testing.T) {
	const start = `{"id":"1","object":"chat.completion","created":1,"model":"m",`
	const usage = `"usage":{"prompt_tokens":3,"completion_tokens":4,"total_tokens":7}`
	cases := []struct {
		name     string
		pieces   []string
		expected string
	}{
		{"words", []string{textPiece("Hello"), textPiece(" you"), lastPiece, countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":"Hello you"},"finish_reason":"stop"}],` + usage + `}`},
		{"nothing said", []string{emptyPiece, lastPiece, countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":""},"finish_reason":"stop"}],` + usage + `}`},
		{"thoughts", []string{choicePiece(`"index":0,"delta":{"reasoning":"H"}`), choicePiece(`"index":0,"delta":{"reasoning":"m"}`), lastPiece, countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":"","reasoning":"Hm"},"finish_reason":"stop"}],` + usage + `}`},
		{"words and two tools", []string{textPiece("Wait"),
			toolPiece(`"index":0,"id":"a","type":"custom","function":{"name":"f","arguments":"{\"x\""}`),
			toolPiece(`"index":1,"id":"b","function":{"name":"g","arguments":"{}"}`),
			toolPiece(`"index":0,"function":{"arguments":":1}"}`), lastPiece, countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":"Wait","tool_calls":[` +
				`{"id":"a","type":"custom","function":{"name":"f","arguments":"{\"x\":1}"}},{"id":"b","type":"function","function":{"name":"g","arguments":"{}"}}]},` +
				`"finish_reason":"tool_calls"}],` + usage + `}`},
		{"two answers, the second first", []string{
			choicePiece(`"index":1,"delta":{"content":"B"},"finish_reason":"stop"`), choicePiece(`"index":0,"delta":{"content":"A"},"finish_reason":"length"`), countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":"A"},"finish_reason":"length"},` +
				`{"index":1,"message":{"role":"assistant","content":"B"},"finish_reason":"stop"}],` + usage + `}`},
		{"fields we do not know, at every level", []string{
			pieceStart + `"fingerprint":"x","choices":[{"index":0,"logprobs":{"content":[1]},"delta":{"content":"A","refusal":"N","tool_calls":[{"index":0,"id":"a","extra":1,"function":{"name":"f","arguments":"","new":2}}]}}]}`,
			pieceStart + `"speed":2,"choices":[{"index":0,"logprobs":{"content":[2]},"delta":{"refusal":"o"},"finish_reason":"stop"}]}`, countPiece},
			start + `"choices":[{"index":0,"message":{"role":"assistant","content":"A","tool_calls":[{"id":"a","type":"function","function":{"name":"f","arguments":"","new":2},"extra":1}],"refusal":"No"},` +
				`"finish_reason":"tool_calls","logprobs":{"content":[1,2]}}],` + usage + `,"fingerprint":"x","speed":2}`},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			answer, err := complete(t, testCase.pieces...)
			if err != nil {
				t.Fatal(err)
			}
			if got, _ := json.Marshal(answer); string(got) != testCase.expected {
				t.Errorf("got      %s\nexpected %s", got, testCase.expected)
			}
		})
	}
}

// The caller has seen nothing yet, so half an answer must be a failure. Then somebody else can be asked.
func TestHalfAWholeAnswerIsAFailure(t *testing.T) {
	answer, err := complete(t, textPiece("Hello"))
	expectFailure(t, err, BrokenAnswer)
	if len(answer.Choices) != 0 {
		t.Errorf("it returned %+v", answer)
	}
}

func TestJoiningUnknownFields(t *testing.T) {
	cases := []struct{ name, old, piece, expected string }{
		{"nothing before", ``, `{"a":1}`, `{"a":1}`},
		{"nothing new", `{"a":1}`, ``, `{"a":1}`},
		{"other fields", `{"a":1}`, `{"b":2}`, `{"a":1,"b":2}`},
		{"the newest counts", `{"a":"x"}`, `{"a":"y"}`, `{"a":"y"}`},
		{"null adds nothing", `{"a":"x"}`, `{"a":null}`, `{"a":"x"}`},
		{"null at the start", `{"b":1}`, `{"a":null}`, `{"a":null,"b":1}`},
		{"after null", `{"a":null}`, `{"a":[1]}`, `{"a":[1]}`},
		{"another type", `{"a":"x"}`, `{"a":[1]}`, `{"a":[1]}`},
		{"texts in pieces", `{"text":"a","refusal":"b","reasoning_content":"c","summary":"d"}`, `{"text":"1","refusal":"2","reasoning_content":"3","summary":"4"}`,
			`{"reasoning_content":"c3","refusal":"b2","summary":"d4","text":"a1"}`},
		{"a number called text", `{"text":1}`, `{"text":2}`, `{"text":2}`},
		{"objects inside", `{"a":{"x":1,"z":{"q":1}}}`, `{"a":{"y":2,"z":{"r":2}}}`, `{"a":{"x":1,"y":2,"z":{"q":1,"r":2}}}`},
		{"lists", `{"a":[1]}`, `{"a":[2,3]}`, `{"a":[1,2,3]}`},
		{"items in pieces", `{"a":[{"index":0,"text":"T"},{"index":1,"text":"U"}]}`, `{"a":[{"index":1,"text":"v"},{"index":2,"text":"W"}]}`,
			`{"a":[{"index":0,"text":"T"},{"index":1,"text":"Uv"},{"index":2,"text":"W"}]}`},
		{"items without an index", `{"a":[{"text":"T"}]}`, `{"a":[{"text":"U"}]}`, `{"a":[{"text":"T"},{"text":"U"}]}`},
		{"a new item with an index after one without", `{"a":[{"text":"T"}]}`, `{"a":[{"index":0,"text":"U"}]}`, `{"a":[{"text":"T"},{"index":0,"text":"U"}]}`},
		{"large numbers keep their digits", `{"a":9007199254740993}`, `{"b":1.10}`, `{"a":9007199254740993,"b":1.10}`},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if got := mergeFields(jsontext.Value(testCase.old), jsontext.Value(testCase.piece)); string(got) != testCase.expected {
				t.Errorf("got %s, expected %s", got, testCase.expected)
			}
		})
	}
}

// OpenRouter sends its thoughts in more than a hundred pieces with the index 0. They are one thought.
func TestRecordedReasoningDetailsBecomeOneItem(t *testing.T) {
	answer := completeRecording(t, "openrouter/streamed.txt")
	var fields struct {
		Details []struct {
			Text string `json:"text"`
		} `json:"reasoning_details"`
	}
	message := answer.Choices[0].Message
	if err := json.Unmarshal(message.Unknown, &fields); err != nil {
		t.Fatal(err)
	}
	if len(fields.Details) != 1 || fields.Details[0].Text != message.Reasoning {
		t.Errorf("there are %d items: %+v", len(fields.Details), fields.Details)
	}
}

// askForWhole asks for an answer in one piece, as the pipeline does.
func askForWhole(ctx context.Context, provider Provider, request chat.Request) (chat.Completion, error) {
	stream, err := provider.Stream(ctx, request)
	if err != nil {
		return chat.Completion{}, err
	}
	defer stream.Close()
	return Collect(stream)
}
