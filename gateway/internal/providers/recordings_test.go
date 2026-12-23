package providers

import (
	"io"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// These tests read what real providers sent. The expected values were read from the recordings by eye.

var folders = []string{"gemini", "gemini-gemma", "groq", "openrouter"}

const endOfGemmasAnswer = "for a returned product or a canceled service."

// A whole answer is put together from a stream, so it must say exactly what the stream says.
func TestWholeAnswersInWords(t *testing.T) {
	for _, folder := range folders {
		t.Run(folder, func(t *testing.T) {
			name := folder + "/streamed.txt"
			streamed := readRecordedStream(t, name)
			choice := completeRecording(t, name).Choices[0]
			if *choice.Message.Content != streamed.text || choice.Message.Reasoning != streamed.reasoning {
				t.Errorf("it says %q and thinks %q", *choice.Message.Content, choice.Message.Reasoning)
			}
			if choice.FinishReason != "stop" || choice.Message.Role != "assistant" {
				t.Errorf("it ends with %q, as %q", choice.FinishReason, choice.Message.Role)
			}
		})
	}
}

func TestWholeAnswersWithATool(t *testing.T) {
	for _, folder := range folders {
		t.Run(folder, func(t *testing.T) {
			answer := completeRecording(t, folder+"/streamed_tool_call.txt")
			choice := answer.Choices[0]
			if choice.Message.Content != nil {
				t.Errorf("it says %q", *choice.Message.Content)
			}
			if choice.FinishReason != "tool_calls" {
				t.Errorf("it ends with %q", choice.FinishReason)
			}
			call := choice.Message.ToolCalls[0]
			if call.ID == "" || call.Type != "function" || call.Index != nil {
				t.Errorf("the call is %+v", call)
			}
			expectOrderLookup(t, []chat.CalledFunction{call.Function})
		})
	}
}

// Google may ask for this signature in the next turn, so it must survive being put together.
func TestTheSignatureSurvives(t *testing.T) {
	answer := completeRecording(t, "gemini/streamed_tool_call.txt")
	if fields := string(answer.Choices[0].Message.ToolCalls[0].Unknown); !strings.Contains(fields, `"thought_signature":"EqQBCqEBAVj`) {
		t.Errorf("the tool call carries %s", fields)
	}
	answer = completeRecording(t, "gemini/streamed.txt")
	if fields := string(answer.Choices[0].Message.Unknown); !strings.Contains(fields, `"thought_signature":"EqQBCqEBAVj`) {
		t.Errorf("the message carries %s", fields)
	}
}

func completeRecording(t *testing.T, name string) chat.Completion {
	t.Helper()
	answer, err := askForWhole(t.Context(), connect(saying(readRecording(t, name))), question(t))
	if err != nil {
		t.Fatal(err)
	}
	return answer
}

func TestStreamedAnswersInWords(t *testing.T) {
	expected := map[string]struct {
		begins, ends string
		thinks       bool
		usage        [3]int
	}{
		"gemini":       {"A refund is the return of money", "overpayment.", false, [3]int{11, 29, 40}},
		"gemini-gemma": {"A refund is the repayment", endOfGemmasAnswer, true, [3]int{11, 253, 264}},
		"groq":         {"A refund", ".", true, [3]int{81, 71, 152}},
		"openrouter":   {"A refund", ".", true, [3]int{26, 262, 288}},
	}
	for _, folder := range folders {
		t.Run(folder, func(t *testing.T) {
			all := readRecordedStream(t, folder+"/streamed.txt")
			wanted := expected[folder]
			if !strings.HasPrefix(all.text, wanted.begins) || !strings.HasSuffix(all.text, wanted.ends) {
				t.Errorf("it says %q", all.text)
			}
			if (all.reasoning != "") != wanted.thinks || strings.Contains(all.text+all.reasoning, "thought>") {
				t.Errorf("it thinks %q", all.reasoning)
			}
			if all.finish != "stop" {
				t.Errorf("it ends with %q", all.finish)
			}
			expectUsage(t, all.usage, wanted.usage)
		})
	}
}

func TestStreamedAnswersWithATool(t *testing.T) {
	for _, folder := range folders {
		t.Run(folder, func(t *testing.T) {
			all := readRecordedStream(t, folder+"/streamed_tool_call.txt")
			if all.text != "" {
				t.Errorf("it says %q", all.text)
			}
			if all.finish != "tool_calls" {
				t.Errorf("it ends with %q", all.finish)
			}
			expectOrderLookup(t, all.tools)
		})
	}
}

func readRecordedStream(t *testing.T, name string) received {
	t.Helper()
	stream, err := connect(saying(readRecording(t, name))).Stream(t.Context(), question(t))
	if err != nil {
		t.Fatal(err)
	}
	all, err := readAll(t, stream)
	if err != io.EOF {
		t.Fatalf("it stopped with %v", err)
	}
	return all
}

// Gemini sent status 200 and some words, and then an error instead of the rest.
func TestTheRecordedBrokenStream(t *testing.T) {
	stream, err := connect(saying(readRecording(t, "gemini-gemma/streamed_broken.txt"))).Stream(t.Context(), question(t))
	if err != nil {
		t.Fatal(err)
	}
	all, err := readAll(t, stream)
	if failure := expectFailure(t, err, ServerError); failure.Status != 503 || !strings.Contains(failure.Explanation, "high demand") {
		t.Errorf("the failure is %+v", failure)
	}
	if all.reasoning == "" || all.finish != "" {
		t.Errorf("before the failure came %+v", all)
	}
}

func TestRecordedRefusals(t *testing.T) {
	cases := []struct {
		file   string
		status int
		kind   FailureKind
		says   string
	}{
		{"gemini/refused_key.json", 400, OurMistake, "Please pass a valid API key"},
		{"gemini/refused_model.json", 404, OurMistake, "models/no-such-model is not found"},
		{"gemini/refused_request.json", 400, CallersMistake, "Invalid role: no-such-role"},
		{"groq/refused_key.json", 401, OurMistake, "Invalid API Key"},
		{"groq/refused_model.json", 404, OurMistake, "The model `no-such-model` does not exist"},
		{"groq/refused_request.json", 400, CallersMistake, "'messages.0'"},
		{"openrouter/refused_key.json", 401, OurMistake, "Missing Authentication header"},
		{"openrouter/refused_model.json", 400, OurMistake, "no-such-model is not a valid model ID"},
		{"openrouter/refused_request.json", 400, CallersMistake, "Provider returned error"},
		{"gemini-gemma/error_503.json", 503, ServerError, "This model is currently experiencing high demand"},
	}
	for _, testCase := range cases {
		t.Run(testCase.file, func(t *testing.T) {
			connection := saying(readRecording(t, testCase.file))
			connection.status = testCase.status
			for name, err := range askBothWays(t, connection) {
				failure := expectFailure(t, err, testCase.kind)
				if failure.Status != testCase.status || !strings.HasPrefix(failure.Explanation, testCase.says) {
					t.Errorf("%s: the failure is %+v", name, failure)
				}
			}
		})
	}
}

// askBothWays asks for a whole and for a streamed answer, and returns both errors.
func askBothWays(t *testing.T, connection *pretendConnection) map[string]error {
	t.Helper()
	provider := connect(connection)
	_, wholeError := askForWhole(t.Context(), provider, question(t))
	_, streamError := provider.Stream(t.Context(), question(t))
	return map[string]error{"whole": wholeError, "streamed": streamError}
}

func expectUsage(t *testing.T, usage chat.Usage, expected [3]int) {
	t.Helper()
	if got := [3]int{usage.PromptTokens, usage.CompletionTokens, usage.TotalTokens}; got != expected {
		t.Errorf("the token count is %v, expected %v", got, expected)
	}
}

func expectOrderLookup(t *testing.T, calls []chat.CalledFunction) {
	t.Helper()
	if len(calls) != 1 || calls[0].Name != "lookup_order" || strings.ReplaceAll(calls[0].Arguments, " ", "") != `{"order_id":"1042"}` {
		t.Errorf("the tool calls are %+v", calls)
	}
}

var _ http.RoundTripper = (*pretendConnection)(nil) // the compiler checks here that the pretend network fits
