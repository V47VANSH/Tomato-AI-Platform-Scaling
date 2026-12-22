package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

const googlesMark = `{"extra_content":{"google":{"thought":true}}}`

func TestThoughtsInAWholeAnswer(t *testing.T) {
	cases := []struct {
		name, content, unknown string
		tools                  int
		spoken, thought        string // spoken is JSON, so that null and "" differ
	}{
		{"marked", "<thought>Hm</thought>Yes", googlesMark, 0, `"Yes"`, "Hm"},
		{"not marked", "<thought>Hm</thought>Yes", ``, 0, `"<thought>Hm</thought>Yes"`, ""},
		{"marked as no thought", "<thought>Hm</thought>Yes", `{"extra_content":{"google":{"thought":false}}}`, 0, `"<thought>Hm</thought>Yes"`, ""},
		{"marked, but not at the start", "Yes <thought>Hm</thought>", googlesMark, 0, `"Yes <thought>Hm</thought>"`, ""},
		{"stopped while thinking", "<thought>Hm", googlesMark, 0, `""`, "Hm"},
		{"then a tool", "<thought>Hm</thought>", googlesMark, 1, `null`, "Hm"},
		{"then words and a tool", "<thought>Hm</thought>Wait", googlesMark, 1, `"Wait"`, "Hm"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			message := chat.AnswerMessage{Content: &testCase.content, Unknown: jsontext.Value(testCase.unknown), ToolCalls: make([]chat.ToolCall, testCase.tools)}
			answer := chat.Completion{Choices: []chat.Choice{{Message: message, FinishReason: "length"}}}
			repairAnswer(&answer)

			repaired := answer.Choices[0]
			if spoken, _ := json.Marshal(repaired.Message.Content); string(spoken) != testCase.spoken {
				t.Errorf("it says %s, expected %s", spoken, testCase.spoken)
			}
			if repaired.Message.Reasoning != testCase.thought {
				t.Errorf("it thinks %q", repaired.Message.Reasoning)
			}
			if repaired.FinishReason != "length" {
				t.Errorf("it ends with %q", repaired.FinishReason)
			}
		})
	}
}

func TestThoughtsInAStream(t *testing.T) {
	marked := func(text string) string {
		return pieceStart + `"choices":[{"index":0,"delta":{"content":"` + text + `","extra_content":{"google":{"thought":true}}},"finish_reason":null}]}`
	}
	cases := []struct {
		name          string
		pieces        []string
		text, thought string
	}{
		{"in pieces", []string{marked("<thought>H"), marked("m"), textPiece("</thought>Yes"), textPiece(" sir")}, "Yes sir", "Hm"},
		{"in one piece", []string{marked("<thought>Hm</thought>Yes")}, "Yes", "Hm"},
		{"the end alone", []string{marked("<thought>Hm"), textPiece("</thought>"), textPiece("Yes")}, "Yes", "Hm"},
		{"not marked", []string{textPiece("<thought>Hm"), textPiece("</thought>Yes")}, "<thought>Hm</thought>Yes", ""},
		{"an end without a start", []string{textPiece("a</thought>b")}, "a</thought>b", ""},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			all, _ := readStream(t, events(append(testCase.pieces, lastPiece, "[DONE]")...))
			if all.text != testCase.text || all.reasoning != testCase.thought {
				t.Errorf("it says %q and thinks %q", all.text, all.reasoning)
			}
		})
	}
}

// If a provider uses both ways to report a thought, both are kept.
func TestThoughtsFromTwoPlaces(t *testing.T) {
	const both = `"content":"<thought>two</thought>Yes","reasoning":"one ","extra_content":{"google":{"thought":true}}`

	whole := `{"choices":[{"message":{` + both + `}}]}`
	answer, err := connect(saying(whole)).Complete(t.Context(), question(t))
	if err != nil || answer.Choices[0].Message.Reasoning != "one two" {
		t.Errorf("whole: %+v, %v", answer, err)
	}

	piece := pieceStart + `"choices":[{"index":0,"delta":{` + both + `},"finish_reason":null}]}`
	if all, _ := readStream(t, events(piece, lastPiece, "[DONE]")); all.reasoning != "one two" {
		t.Errorf("streamed: %+v", all)
	}
}

func TestCountingTokens(t *testing.T) {
	cases := map[[3]int][3]int{ // question, answer, together
		{10, 20, 30}: {10, 20, 30},
		{10, 20, 35}: {10, 25, 35}, // 5 were thought
		{10, 20, 0}:  {10, 20, 30}, // the total is missing
		{10, 20, 29}: {10, 20, 30}, // the total is wrong
		{0, 0, 0}:    {0, 0, 0},
	}
	for told, expected := range cases {
		usage := chat.Usage{PromptTokens: told[0], CompletionTokens: told[1], TotalTokens: told[2]}
		countReasoning(&usage)
		expectUsage(t, usage, expected)
	}
}
