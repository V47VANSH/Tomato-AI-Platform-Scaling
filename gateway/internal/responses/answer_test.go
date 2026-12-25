package responses

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"slices"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// A thought, a text, a call of a function and one of a custom tool, as a provider streams them.
var pieces = []chat.Chunk{
	piece(chat.Delta{Role: "assistant", Reasoning: "Hm."}),
	piece(chat.Delta{Content: new("I ")}), piece(chat.Delta{Content: new("look.")}),
	piece(chat.Delta{ToolCalls: []chat.ToolCall{{Index: new(0), ID: "a", Function: chat.CalledFunction{Name: "find", Arguments: `{"x"`}}}}),
	piece(chat.Delta{ToolCalls: []chat.ToolCall{{Index: new(0), Function: chat.CalledFunction{Arguments: `:1}`}}}}),
	piece(chat.Delta{ToolCalls: []chat.ToolCall{{Index: new(1), ID: "b", Function: chat.CalledFunction{Name: "patch", Arguments: `{"input":"+ li`}}}}),
	piece(chat.Delta{ToolCalls: []chat.ToolCall{{Index: new(1), Function: chat.CalledFunction{Arguments: `ne"}`}}}}),
	{Choices: []chat.ChunkChoice{{FinishReason: new("tool_calls")}}},
	{Usage: &chat.Usage{PromptTokens: 10, CompletionTokens: 4, Unknown: jsontext.Value(`{"prompt_tokens_details":{"cached_tokens":6}}`)}},
}

var whole = chat.Completion{
	Choices: []chat.Choice{{FinishReason: "tool_calls", Message: chat.AnswerMessage{Reasoning: "Hm.", Content: new("I look."), ToolCalls: []chat.ToolCall{
		{ID: "a", Function: chat.CalledFunction{Name: "find", Arguments: `{"x":1}`}},
		{ID: "b", Function: chat.CalledFunction{Name: "patch", Arguments: `{"input":"+ line"}`}},
	}}}},
	Usage: *pieces[len(pieces)-1].Usage,
}

func piece(delta chat.Delta) chat.Chunk {
	return chat.Chunk{Choices: []chat.ChunkChoice{{Delta: delta}}}
}

func newAnswer() *Answer {
	return &Answer{ID: "1", Model: "auto-model", Asked: Asked{customTools: map[string]bool{"patch": true}}}
}

type told struct {
	Type     string `json:"type"`
	Number   int    `json:"sequence_number"`
	Response struct {
		Status     string         `json:"status"`
		Output     jsontext.Value `json:"output"`
		Usage      jsontext.Value `json:"usage"`
		Incomplete jsontext.Value `json:"incomplete_details"`
		Error      jsontext.Value `json:"error"`
	} `json:"response"`
}

func stream(t *testing.T, answer *Answer, pieces []chat.Chunk) []told {
	t.Helper()
	var all []told
	for _, piece := range pieces {
		for _, event := range answer.Write(piece) {
			var one told
			if err := json.Unmarshal(event.Data, &one); err != nil || one.Type != event.Type || one.Number != len(all) {
				t.Fatalf("event %d is %s %s: %v", len(all), event.Type, event.Data, err)
			}
			all = append(all, one)
		}
	}
	return all
}

func TestAStreamedAnswer(t *testing.T) {
	var kinds []string
	events := stream(t, newAnswer(), pieces)
	for _, event := range events {
		kinds = append(kinds, strings.TrimPrefix(event.Type, "response."))
	}
	expected := []string{
		"created", "in_progress",
		"output_item.added", "content_part.added", "reasoning_text.delta", "reasoning_text.done", "content_part.done", "output_item.done",
		"output_item.added", "content_part.added", "output_text.delta", "output_text.delta", "output_text.done", "content_part.done", "output_item.done",
		"output_item.added", "function_call_arguments.delta", "function_call_arguments.delta", "function_call_arguments.done", "output_item.done",
		"output_item.added", "custom_tool_call_input.delta", "custom_tool_call_input.done", "output_item.done",
		"completed",
	}
	if !slices.Equal(kinds, expected) {
		t.Errorf("got %q", kinds)
	}

	// Whoever does not stream gets the same.
	var inOnePiece struct {
		Status string         `json:"status"`
		Output jsontext.Value `json:"output"`
		Usage  jsontext.Value `json:"usage"`
	}
	if err := json.Unmarshal(newAnswer().WriteWhole(whole), &inOnePiece); err != nil {
		t.Fatal(err)
	}
	last := events[len(events)-1].Response
	if string(last.Output) != string(inOnePiece.Output) || string(last.Usage) != string(inOnePiece.Usage) || inOnePiece.Status != "completed" {
		t.Errorf("streamed %s %s\nwhole    %s %s", last.Output, last.Usage, inOnePiece.Output, inOnePiece.Usage)
	}
	for _, part := range []string{`"arguments":"{\"x\":1}"`, `"input":"+ line"`, `"text":"I look."`, `"text":"Hm."`, `"id":"ctc_1_3"`, `"call_id":"b"`} {
		if !strings.Contains(string(last.Output), part) {
			t.Errorf("%s is missing in %s", part, last.Output)
		}
	}
	if usage := string(last.Usage); !strings.Contains(usage, `"cached_tokens":6`) || !strings.Contains(usage, `"total_tokens":14`) {
		t.Errorf("counted %s", usage)
	}
}

func TestAnAnswerThatDoesNotEndWell(t *testing.T) {
	cut := stream(t, newAnswer(), []chat.Chunk{
		piece(chat.Delta{Content: new("I ")}), {Choices: []chat.ChunkChoice{{FinishReason: new("length")}}}, {Usage: &chat.Usage{}},
	})
	if last := cut[len(cut)-1]; last.Type != "response.incomplete" || last.Response.Status != "incomplete" || !strings.Contains(string(last.Response.Incomplete), "max_output_tokens") {
		t.Errorf("got %+v", last)
	}

	broken := newAnswer()
	broken.Write(piece(chat.Delta{Content: new("I ")}))
	if event := broken.Fail(chat.Unavailable("It broke off.", 0)); event.Type != "response.failed" || !strings.Contains(string(event.Data), `"message":"It broke off."`) {
		t.Errorf("got %s %s", event.Type, event.Data)
	}
}
