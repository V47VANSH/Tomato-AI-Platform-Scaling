package anthropic

import (
	"os"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func readAnswer(t *testing.T, reader *Reader) []chat.Chunk {
	t.Helper()
	text, err := os.ReadFile("testdata/thinks_and_calls_a_tool.txt")
	if err != nil {
		t.Fatal(err)
	}
	var pieces []chat.Chunk
	for line := range strings.Lines(string(text)) {
		data, isData := strings.CutPrefix(line, "data: ")
		if !isData {
			continue
		}
		piece, isUseful, err := reader.Read([]byte(strings.TrimSpace(data)))
		if err != nil {
			t.Fatal(err)
		}
		if isUseful {
			pieces = append(pieces, piece)
		}
	}
	if !reader.IsFinished {
		t.Error("the answer has not ended")
	}
	return append(pieces, reader.Usage())
}

func TestAnAnswerInOpenAIsFormat(t *testing.T) {
	text, thought, arguments, finish := "", "", "", ""
	pieces := readAnswer(t, &Reader{})
	for _, piece := range pieces[:len(pieces)-1] {
		delta := piece.Choices[0].Delta
		if delta.Content != nil {
			text += *delta.Content
		}
		thought += delta.Reasoning
		for _, call := range delta.ToolCalls {
			arguments += call.Function.Name + call.Function.Arguments
		}
		if piece.Choices[0].FinishReason != nil {
			finish = *piece.Choices[0].FinishReason
		}
	}
	if text != "Let me look." || thought != "The order is needed." || arguments != `get_order{"id": 7}` || finish != "tool_calls" {
		t.Errorf("got %q, %q, %q, %q", text, thought, arguments, finish)
	}
	usage := pieces[len(pieces)-1].Usage
	if usage.PromptTokens != 4125 || usage.CompletionTokens != 89 || usage.TotalTokens != 4214 {
		t.Errorf("got %+v", usage)
	}
	sameJSON(t, string(usage.Unknown), `{"prompt_tokens_details": {"cached_tokens": 4000, "cache_write_tokens": 100}}`)
}

// Whoever speaks the format on both sides gets every event as it was, also those that we do not understand.
func TestTheEventsOfAProviderGoOnAsTheyAre(t *testing.T) {
	expected, err := os.ReadFile("testdata/thinks_and_calls_a_tool.txt")
	if err != nil {
		t.Fatal(err)
	}
	var got strings.Builder
	writer := Writer{Model: "ours"}
	for _, piece := range readAnswer(t, &Reader{KeepsOriginals: true}) {
		for _, event := range writer.Write(piece) {
			got.WriteString("event: " + event.Type + "\ndata: " + string(event.Data) + "\n\n")
		}
	}
	if got.String() != string(expected) {
		t.Errorf("got\n%s", got.String())
	}
}

func TestAWholeMessageIsPutTogether(t *testing.T) {
	var whole Whole
	for _, piece := range readAnswer(t, &Reader{KeepsOriginals: true}) {
		if piece.Original != nil {
			whole.Add(*piece.Original)
		}
	}
	sameJSON(t, string(whole.Message()), `{
		"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": "tool_use", "stop_sequence": null,
		"usage": {"input_tokens": 25, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 4000, "output_tokens": 89},
		"content": [
			{"type": "thinking", "thinking": "The order is needed.", "signature": "EqQBCgIYAhIM1gbcDa9GJwZA2b3hGgxBdjrkzLoky3dl1pkiMOYds0123456789012345678901234567"},
			{"type": "text", "text": "Let me look."},
			{"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"id": 7}}
		]
	}`)
}

// The pieces of an answer from a provider with OpenAI's format become events in the right order.
func TestAnAnswerOfAnotherProviderBecomesEvents(t *testing.T) {
	var kinds []string
	var arguments strings.Builder
	writer := Writer{Model: "groq/some-model"}
	for _, piece := range readAnswer(t, &Reader{}) {
		for _, event := range writer.Write(piece) {
			kinds = append(kinds, event.Type)
			if strings.Contains(string(event.Data), "partial_json") {
				arguments.WriteString(readText(readFields(readFields(event.Data)["delta"])["partial_json"]))
			}
			if event.Type == messageStart && !strings.Contains(string(event.Data), `"model":"groq/some-model"`) {
				t.Errorf("another model: %s", event.Data)
			}
			if event.Type == messageDelta {
				sameJSON(t, string(event.Data), `{"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": null},
					"usage": {"input_tokens": 25, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 4000, "output_tokens": 89}}`)
			}
		}
	}
	expected := "message_start ping content_block_start content_block_delta content_block_delta content_block_stop " +
		"content_block_start content_block_delta content_block_delta content_block_stop message_delta message_stop"
	if strings.Join(kinds, " ") != expected {
		t.Errorf("got %s", strings.Join(kinds, " "))
	}
	if arguments.String() != `{"id": 7}` {
		t.Errorf("got the arguments %s", arguments.String())
	}
}
