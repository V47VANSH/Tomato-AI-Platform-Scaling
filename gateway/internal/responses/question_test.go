package responses

import (
	"encoding/json/v2"
	"strings"
	"testing"
)

func TestAConversationBecomesMessages(t *testing.T) {
	request, asked, problem := ReadQuestion([]byte(`{
		"model": "auto", "instructions": "Be kind.", "stream": true, "store": true, "max_output_tokens": 50,
		"reasoning": {"effort": "low", "summary": "auto"}, "parallel_tool_calls": true, "tool_choice": {"type": "custom", "name": "patch"},
		"text": {"format": {"type": "json_schema", "name": "refund", "schema": {"type": "object"}, "strict": true}},
		"tools": [
			{"type": "function", "name": "find", "parameters": {"type": "object"}, "strict": false},
			{"type": "custom", "name": "patch", "description": "Changes a file.", "format": {"type": "grammar", "syntax": "lark", "definition": "start: LINE+"}},
			{"type": "web_search"}],
		"input": [
			{"role": "developer", "content": "Short answers."},
			{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Look"}, {"type": "input_image", "image_url": "data:image/png;base64,AA", "detail": "low"}]},
			{"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "secret"},
			{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "I look."}]},
			{"type": "function_call", "call_id": "a", "name": "find", "arguments": "{\"x\":1}"},
			{"type": "custom_tool_call", "call_id": "b", "name": "patch", "input": "+ line"},
			{"type": "function_call_output", "call_id": "a", "output": [{"type": "input_text", "text": "found"}, {"type": "input_image", "image_url": "data:image/png;base64,BB"}]},
			{"type": "custom_tool_call_output", "call_id": "b", "output": "done"},
			{"role": "user", "content": "And now?"}]}`))
	if problem != nil {
		t.Fatal(problem)
	}
	written, err := json.Marshal(request, json.Deterministic(true))
	if err != nil {
		t.Fatal(err)
	}
	for name, expected := range map[string]string{
		"instructions":  `"messages":[{"role":"system","content":"Be kind."},{"role":"system","content":"Short answers."}`,
		"a picture":     `{"role":"user","content":[{"type":"text","text":"Look"},{"type":"image_url","image_url":{"url":"data:image/png;base64,AA","detail":"low"}}]}`,
		"both calls":    `{"role":"assistant","content":"I look.","tool_calls":[{"id":"a","type":"function","function":{"name":"find","arguments":"{\"x\":1}"}},{"id":"b","type":"function","function":{"name":"patch","arguments":"{\"input\":\"+ line\"}"}}]}`,
		"their results": `{"role":"tool","content":"found","tool_call_id":"a"},{"role":"tool","content":"done","tool_call_id":"b"},{"role":"user","content":[{"type":"image_url","image_url":{"url":"data:image/png;base64,BB"}}]},{"role":"user","content":"And now?"}]`,
		"the grammar":   `The input must follow this grammar:\nstart: LINE+`,
		"the schema":    `"response_format":{"type":"json_schema","json_schema":{"name":"refund","schema":{"type":"object"},"strict":true}}`,
		"the choice":    `"tool_choice":{"function":{"name":"patch"},"type":"function"}`,
		"the effort":    `"reasoning_effort":"low"`,
		"the limit":     `"max_completion_tokens":50`,
	} {
		if !strings.Contains(string(written), expected) {
			t.Errorf("%s: %s is missing in %s", name, expected, written)
		}
	}
	for _, left := range []string{"web_search", "secret", "parallel_tool_calls", "store"} {
		if strings.Contains(string(written), left) {
			t.Errorf("%q must not go to a provider: %s", left, written)
		}
	}
	if len(asked.tools) != 2 || !asked.customTools["patch"] {
		t.Errorf("remembered %+v", asked)
	}
}

func TestWhatCannotBeAnswered(t *testing.T) {
	for field, body := range map[string]string{
		"model":                `{"input": "hi"}`,
		"input":                `{"model": "auto", "input": []}`,
		"input[0].type":        `{"model": "auto", "input": [{"type": "computer_call"}]}`,
		"input[0].role":        `{"model": "auto", "input": [{"role": "tool", "content": "x"}]}`,
		"input[0].content":     `{"model": "auto", "input": [{"role": "user"}]}`,
		"input[1]":             `{"model": "auto", "input": [{"role": "user", "content": "x"}, {"type": "item_reference", "id": "msg_1"}]}`,
		"previous_response_id": `{"model": "auto", "input": "hi", "previous_response_id": "resp_1"}`,
		"conversation":         `{"model": "auto", "input": "hi", "conversation": {"id": "conv_1"}}`,
		"background":           `{"model": "auto", "input": "hi", "background": true}`,
		"temperature":          `{"model": "auto", "input": "hi", "temperature": 3}`,
		"max_output_tokens":    `{"model": "auto", "input": "hi", "max_output_tokens": 0}`,
		"tool_choice":          `{"model": "auto", "input": "hi", "tools": [{"type": "function", "name": "f"}], "tool_choice": {"type": "file_search"}}`,
	} {
		if _, _, problem := ReadQuestion([]byte(body)); problem == nil || problem.Param != field {
			t.Errorf("%s: got %+v", field, problem)
		}
	}
	// A program that sends these as null has no wish.
	if _, _, problem := ReadQuestion([]byte(`{"model": "auto", "input": "hi", "previous_response_id": null, "conversation": null, "prompt": null, "reasoning": null, "text": null}`)); problem != nil {
		t.Error(problem)
	}
}
