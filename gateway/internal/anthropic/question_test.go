package anthropic

import (
	"encoding/json/v2"
	"reflect"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// sameJSON compares two JSON texts, whatever the order of their fields.
func sameJSON(t *testing.T, got, expected string) {
	t.Helper()
	var first, second any
	if err := json.Unmarshal([]byte(got), &first); err != nil {
		t.Fatalf("not JSON: %s", got)
	}
	if err := json.Unmarshal([]byte(expected), &second); err != nil {
		t.Fatalf("the test expects something that is not JSON: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Errorf("got\n%s\nexpected\n%s", got, expected)
	}
}

func written(t *testing.T, value any) string {
	t.Helper()
	text, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return string(text)
}

const conversation = `{
	"model": "claude", "max_tokens": 500, "stream": true, "thinking": {"type": "adaptive"}, "metadata": {"user_id": "u1"},
	"system": [{"type": "text", "text": "x-anthropic-billing-header: v=1;"}, {"type": "text", "text": "Be kind.", "cache_control": {"type": "ephemeral"}}],
	"stop_sequences": ["END"], "tool_choice": {"type": "any", "disable_parallel_tool_use": true},
	"tools": [
		{"name": "get_order", "description": "Finds an order", "input_schema": {"type": "object"}},
		{"type": "web_search_20260318", "name": "web_search"}
	],
	"messages": [
		{"role": "user", "content": "Where is order 7?"},
		{"role": "assistant", "content": [
			{"type": "thinking", "thinking": "", "signature": "abc"},
			{"type": "text", "text": "Let me look."},
			{"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"id": 7}}
		]},
		{"role": "user", "content": [
			{"type": "tool_result", "tool_use_id": "toolu_1", "is_error": true, "content": [{"type": "text", "text": "not found"}]},
			{"type": "text", "text": "Look again."},
			{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
		]}
	]
}`

func TestOtherProvidersGetTheQuestionInOpenAIsFormat(t *testing.T) {
	request, problem := ReadQuestion([]byte(conversation), nil)
	if problem != nil {
		t.Fatal(problem)
	}
	sameJSON(t, written(t, request), `{
		"model": "claude", "stream": true, "max_completion_tokens": 500, "stop": ["END"], "tool_choice": "required", "parallel_tool_calls": false,
		"tools": [{"type": "function", "function": {"name": "get_order", "description": "Finds an order", "parameters": {"type": "object"}}}],
		"messages": [
			{"role": "system", "content": "Be kind."},
			{"role": "user", "content": "Where is order 7?"},
			{"role": "assistant", "content": "Let me look.", "tool_calls": [{"id": "toolu_1", "type": "function", "function": {"name": "get_order", "arguments": "{\"id\": 7}"}}]},
			{"role": "tool", "tool_call_id": "toolu_1", "content": "Error: not found"},
			{"role": "user", "content": [{"type": "text", "text": "Look again."}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}
		]
	}`)
}

func TestAProviderOfTheSameFormatGetsTheOriginal(t *testing.T) {
	request, problem := ReadQuestion([]byte(conversation), nil)
	if problem != nil {
		t.Fatal(problem)
	}
	request.Model = "claude-opus-5-6"
	body, err := WriteQuestion(request)
	if err != nil {
		t.Fatal(err)
	}
	sameJSON(t, string(body), strings.Replace(conversation, `"model": "claude"`, `"model": "claude-opus-5-6"`, 1))
}

func TestAQuestionInOpenAIsFormatIsTranslated(t *testing.T) {
	request, problem := chat.ReadRequest([]byte(`{
		"model": "claude-opus-5-6", "temperature": 0.5, "seed": 7, "stop": "END", "reasoning_effort": "minimal",
		"tool_choice": {"type": "function", "function": {"name": "get_order"}},
		"response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": {"type": "object"}}},
		"tools": [{"type": "function", "function": {"name": "get_order", "parameters": {"type": "object"}}}],
		"messages": [
			{"role": "system", "content": "Be kind."},
			{"role": "user", "content": [{"type": "text", "text": "Orders 7 and 8?"}, {"type": "image_url", "image_url": {"url": "https://x.example/a.png"}}]},
			{"role": "assistant", "content": null, "tool_calls": [
				{"id": "a", "type": "function", "function": {"name": "get_order", "arguments": "{\"id\": 7}"}},
				{"id": "b", "type": "function", "function": {"name": "get_order", "arguments": ""}}
			]},
			{"role": "tool", "tool_call_id": "a", "content": "on its way"},
			{"role": "tool", "tool_call_id": "b", "content": "lost"},
			{"role": "user", "content": "And now?"}
		]
	}`))
	if problem != nil {
		t.Fatal(problem)
	}
	body, err := WriteQuestion(request)
	if err != nil {
		t.Fatal(err)
	}
	sameJSON(t, string(body), `{
		"model": "claude-opus-5-6", "max_tokens": 16000, "stream": true, "stop_sequences": ["END"],
		"system": [{"type": "text", "text": "Be kind."}],
		"output_config": {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}},
		"tool_choice": {"type": "tool", "name": "get_order"},
		"tools": [{"name": "get_order", "input_schema": {"type": "object"}}],
		"messages": [
			{"role": "user", "content": [{"type": "text", "text": "Orders 7 and 8?"}, {"type": "image", "source": {"type": "url", "url": "https://x.example/a.png"}}]},
			{"role": "assistant", "content": [
				{"type": "tool_use", "id": "a", "name": "get_order", "input": {"id": 7}},
				{"type": "tool_use", "id": "b", "name": "get_order", "input": {}}
			]},
			{"role": "user", "content": [
				{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": "on its way"}]},
				{"type": "tool_result", "tool_use_id": "b", "content": [{"type": "text", "text": "lost"}]},
				{"type": "text", "text": "And now?"}
			]}
		]
	}`)
}

func TestWhatTheFormatCannotSayIsRefused(t *testing.T) {
	for name, body := range map[string]string{
		"several answers": `{"model":"m","n":2,"messages":[{"role":"user","content":"Hello"}]}`,
		"recorded speech": `{"model":"m","messages":[{"role":"user","content":[{"type":"input_audio","input_audio":{"data":"AAAA"}}]}]}`,
		"broken call":     `{"model":"m","messages":[{"role":"assistant","tool_calls":[{"id":"a","function":{"name":"f","arguments":"{"}}]}]}`,
	} {
		request, problem := chat.ReadRequest([]byte(body))
		if problem != nil {
			t.Fatal(problem)
		}
		if _, err := WriteQuestion(request); err == nil {
			t.Errorf("%s: it was written", name)
		}
	}
}
