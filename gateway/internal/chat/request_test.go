package chat

import (
	"encoding/json/v2"
	"net/http"
	"strings"
	"testing"
)

const hello = `"messages":[{"role":"user","content":"Hello"}]`

func readGood(t *testing.T, body string) Request {
	t.Helper()
	request, problem := ReadRequest([]byte(body))
	if problem != nil {
		t.Fatalf("refused: %v", problem)
	}
	return request
}

// A provider must receive everything the caller sent, also what the gateway has never heard of.
func TestARequestLeavesAsItCame(t *testing.T) {
	bodies := map[string]string{
		"smallest":            `{"model":"auto",` + hello + `}`,
		"unknown fields":      `{"model":"auto",` + hello + `,"seed":7,"new_feature":{"deep":[1.0,null,{"a":"b"}]}}`,
		"zero is not nothing": `{"model":"auto",` + hello + `,"temperature":0,"stream_options":{"include_usage":true,"new":1},"stream":true}`,
		"large number":        `{"model":"auto",` + hello + `,"seed":9007199254740993}`,
		"parts and images":    `{"model":"auto","messages":[{"role":"user","content":[{"type":"text","text":"Hi"},{"type":"image_url","image_url":{"url":"https://example.com/a.png"}}],"name":"Asha"}]}`,
		"tools and limits":    `{"model":"auto",` + hello + `,"tools":[{"type":"function","function":{"name":"lookup_order","parameters":{}}}],"tool_choice":"auto","max_tokens":1,"max_completion_tokens":1,"response_format":{"type":"json_schema","json_schema":{"name":"x","schema":{}}}}`,
		"an agent's turns": `{"model":"auto","messages":[{"role":"assistant","content":null,"tool_calls":[{"id":"call_1","type":"function","function":{"name":"f","arguments":"{}"},"extra_content":{"google":{"thought_signature":"abc"}}}]},` +
			`{"role":"tool","content":"done","tool_call_id":"call_1"}]}`,
	}
	for name, body := range bodies {
		t.Run(name, func(t *testing.T) {
			written, err := json.Marshal(readGood(t, body))
			if err != nil {
				t.Fatal(err)
			}
			expectSameJSON(t, string(written), body)
		})
	}
}

func TestRefusedRequests(t *testing.T) {
	cases := []struct{ name, body, field, message string }{
		{"nothing", ``, "", "The body is not valid JSON."},
		{"half", `{"model":"auto"`, "", "The body is not valid JSON."},
		{"two bodies", `{"model":"auto",` + hello + `}{}`, "", "The body is not valid JSON."},
		{"the same field twice", `{"model":"auto","model":"other",` + hello + `}`, "", "The body is not valid JSON."},
		{"a list", `[]`, "", "The body is not valid JSON."},
		{"no model", `{` + hello + `}`, "model", `"model" is missing. Send the name of a model or route, or "auto".`},
		{"model is a number", `{"model":5,` + hello + `}`, "model", `"model" has the wrong type.`},
		{"no messages", `{"model":"auto"}`, "messages", `"messages" must hold at least one message.`},
		{"empty messages", `{"model":"auto","messages":[]}`, "messages", `"messages" must hold at least one message.`},
		{"no role", `{"model":"auto","messages":[{"role":"user"},{"content":"Hi"}]}`, "messages[1].role", `"messages[1].role" is missing.`},
		{"role is a number", `{"model":"auto","messages":[{"role":1}]}`, "messages[0].role", `"messages[0].role" has the wrong type.`},
		{"too cold", `{"model":"auto",` + hello + `,"temperature":-0.01}`, "temperature", `"temperature" must be between 0 and 2.`},
		{"too warm", `{"model":"auto",` + hello + `,"temperature":2.01}`, "temperature", `"temperature" must be between 0 and 2.`},
		{"no room to answer", `{"model":"auto",` + hello + `,"max_tokens":0}`, "max_tokens", `"max_tokens" must be at least 1.`},
		{"no room, new name", `{"model":"auto",` + hello + `,"max_completion_tokens":0}`, "max_completion_tokens", `"max_completion_tokens" must be at least 1.`},
		{"a saved prompt without a name", `{"model":"auto","tomato":{"prompt":{}}}`, "tomato.prompt.name", `"tomato.prompt.name" is missing.`},
		{"a variable that is no text", `{"model":"auto","tomato":{"prompt":{"name":"refund","variables":{"amount":5}}}}`, "tomato.prompt.variables.amount", `"tomato.prompt.variables.amount" has the wrong type.`},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			_, problem := ReadRequest([]byte(testCase.body))
			if problem == nil {
				t.Fatal("accepted")
			}
			if problem.Status != http.StatusBadRequest || problem.Code != CodeInvalidRequest {
				t.Errorf("got status %d and code %q", problem.Status, problem.Code)
			}
			if problem.Param != testCase.field || problem.Message != testCase.message {
				t.Errorf("got field %q and message %q", problem.Param, problem.Message)
			}
		})
	}
}

func TestValuesAtTheLimitAreAccepted(t *testing.T) {
	for _, field := range []string{`"temperature":0`, `"temperature":2`, `"max_tokens":1`, `"max_completion_tokens":1`, `"max_tokens":null`} {
		readGood(t, `{"model":"auto",`+hello+`,`+field+`}`)
	}
}

// Errors are logged, and a request may hold personal data.
func TestAnErrorNeverRepeatsTheCallersText(t *testing.T) {
	for _, body := range []string{`{"model":"auto","messages":"98765 43210"}`, `{"model":"98765 43210`, `98765 43210`} {
		if _, problem := ReadRequest([]byte(body)); problem == nil || strings.Contains(problem.Error(), "98765") {
			t.Errorf("for %s the error is %v", body, problem)
		}
	}
}

func TestQuestionsAboutARequest(t *testing.T) {
	cases := []struct {
		fields            string
		usage, jsonSchema bool
	}{
		{`"stream":true`, false, false},
		{`"stream_options":{}`, false, false},
		{`"stream_options":{"include_usage":true}`, true, false},
		{`"response_format":{"type":"json_object"}`, false, false},
		{`"response_format":{"type":"json_schema"}`, false, true},
	}
	for _, testCase := range cases {
		request := readGood(t, `{"model":"auto",`+hello+`,`+testCase.fields+`}`)
		if request.WantsUsage() != testCase.usage {
			t.Errorf("%s: WantsUsage is %t", testCase.fields, request.WantsUsage())
		}
		if request.NeedsJSONSchema() != testCase.jsonSchema {
			t.Errorf("%s: NeedsJSONSchema is %t", testCase.fields, request.NeedsJSONSchema())
		}
	}
}
