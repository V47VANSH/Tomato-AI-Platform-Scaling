package providers

import (
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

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
		{"marked as no thought", []string{strings.ReplaceAll(marked("<thought>Hm"), "true", "false")}, "<thought>Hm", ""},
		{"marked, but not at the start", []string{marked("Yes <thought>Hm")}, "Yes <thought>Hm", ""},
		{"stopped while thinking", []string{marked("<thought>Hm")}, "", "Hm"},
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
