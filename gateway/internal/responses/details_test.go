package responses

import (
	"encoding/json/v2"
	"reflect"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// sameJSON compares two JSON texts, whatever the order of their fields.
func sameJSON(t *testing.T, got, expected string) {
	t.Helper()
	var first, second any
	if json.Unmarshal([]byte(got), &first) != nil || json.Unmarshal([]byte(expected), &second) != nil {
		t.Fatalf("not JSON: %s\nor: %s", got, expected)
	}
	if !reflect.DeepEqual(first, second) {
		t.Errorf("got\n%s\nexpected\n%s", got, expected)
	}
}

func read(t *testing.T, body string) (chat.Request, Asked) {
	t.Helper()
	request, asked, problem := ReadQuestion([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	return request, asked
}

func TestEachSetting(t *testing.T) {
	for name, test := range map[string]struct{ asked, expected string }{
		"the coldest and the shortest": {`,"temperature":0,"max_output_tokens":1`, `,"temperature":0,"max_completion_tokens":1`},
		"the warmest":                  {`,"temperature":2`, `,"temperature":2`},
		"a choice without tools":       {`,"tool_choice":"required","parallel_tool_calls":false`, ``},
		"a tool without a form": {
			`,"tools":[{"type":"function","name":"f"}],"parallel_tool_calls":false,"tool_choice":"none"`,
			`,"tools":[{"type":"function","function":{"name":"f","description":""}}],"parallel_tool_calls":false,"tool_choice":"none"`,
		},
		"a tool whose form is null": {
			`,"tools":[{"type":"function","name":"f","parameters":null,"strict":true}]`,
			`,"tools":[{"type":"function","function":{"name":"f","description":"","strict":true}}]`,
		},
		"a tool with a form": {
			`,"tools":[{"type":"function","name":"f","description":"Finds","parameters":{"type":"object"}}]`,
			`,"tools":[{"type":"function","function":{"name":"f","description":"Finds","parameters":{"type":"object"}}}]`,
		},
		"any JSON":     {`,"text":{"format":{"type":"json_object"}}`, `,"response_format":{"type":"json_object"}`},
		"a plain text": {`,"text":{"format":{"type":"text"}}`, ``},
	} {
		t.Run(name, func(t *testing.T) {
			request, _ := read(t, `{"model":"m","input":"Hi"`+test.asked+`}`)
			sameJSON(t, string(write(request)), `{"model":"m","messages":[{"role":"user","content":"Hi"}]`+test.expected+`}`)
		})
	}
}

// A custom tool takes a text. For a provider it is a function with one text, and its rules stand in the description.
func TestACustomTool(t *testing.T) {
	for format, description := range map[string]string{
		``:                             `Writes`,
		`,"format":{"type":"text"}`:    `Writes`,
		`,"format":{"definition":"x"}`: `Writes\n\nThe input must follow this grammar:\nx`,
	} {
		request, asked := read(t, `{"model":"m","input":"Hi","tools":[{"type":"custom","name":"f","description":"Writes"`+format+`}]}`)
		sameJSON(t, string(request.Tools[0]), `{"type":"function","function":{"name":"f","description":"`+description+`","parameters":`+string(customParameters)+`}}`)
		sameJSON(t, string(write(describeTool(asked.tools[0]))), `{"type":"custom","name":"f","description":"Writes"}`)
	}
}

func TestEachItemOfAnInput(t *testing.T) {
	const call = `{"type":"function_call","call_id":"a","name":"f","arguments":"{}"}`
	const called = `{"role":"assistant","tool_calls":[{"id":"a","type":"function","function":{"name":"f","arguments":"{}"}}]}`
	for name, test := range map[string]struct{ items, expected string }{
		"a call at the beginning": {call, called},
		"a call after a question": {`{"role":"user","content":"Hi"},` + call, `{"role":"user","content":"Hi"},` + called},
		"an answer, and then its call": {
			`{"role":"assistant","content":"I look."},` + call,
			`{"role":"assistant","content":"I look.","tool_calls":[{"id":"a","type":"function","function":{"name":"f","arguments":"{}"}}]}`,
		},
		"a refusal": {`{"role":"assistant","content":[{"type":"refusal","refusal":"No."}]}`, `{"role":"assistant","content":"No."}`},
		"something that OpenAI has kept": {
			`{"role":"user","content":[{"type":"input_file","file_id":"f1"}]}`,
			`{"role":"user","content":"[A part of this message was left out, because it is stored at OpenAI or this model cannot read it]"}`,
		},
		"a document": {
			`{"role":"user","content":[{"type":"input_file","filename":"bill","file_data":"data:application/pdf;base64,AA"}]}`,
			`{"role":"user","content":[{"type":"file","file":{"filename":"bill","file_data":"data:application/pdf;base64,AA"}}]}`,
		},
		"a picture of a tool, and then a new call": {
			call + `,{"type":"function_call_output","call_id":"a","output":[{"type":"input_image","image_url":"u"}]},` + call,
			called + `,{"role":"tool","tool_call_id":"a","content":""},{"role":"user","content":[{"type":"image_url","image_url":{"url":"u"}}]},` + called,
		},
	} {
		t.Run(name, func(t *testing.T) {
			request, _ := read(t, `{"model":"m","input":[`+test.items+`]}`)
			sameJSON(t, string(write(request.Messages)), `[`+test.expected+`]`)
		})
	}
	for _, body := range []string{`{"model":"m"}`, `{"model":"m","input":7}`, `{"model":"m","input":[{"type":"function_call_output","call_id":"a"}]}`} {
		if _, _, problem := ReadQuestion([]byte(body)); problem == nil {
			t.Errorf("%s is accepted", body)
		}
	}
}

// The object around an answer repeats what was asked. What nobody said has the value that OpenAI would write there.
func TestTheObjectAroundAnAnswer(t *testing.T) {
	const always = `"id":"resp_1","object":"response","created_at":0,"model":"ours","error":null,"store":false,
		"previous_response_id":null,"truncation":"disabled","metadata":{}`
	for name, test := range map[string]struct {
		asked, expected string
		answer          chat.Completion
	}{
		"nothing was said": {
			``, `"status":"completed","output":[],"incomplete_details":null,"instructions":null,"max_output_tokens":null,"temperature":null,
				"top_p":null,"parallel_tool_calls":true,"tools":[],"tool_choice":"auto","text":{"format":{"type":"text"}},
				"reasoning":{"effort":null,"summary":null},"usage":{"input_tokens":0,"input_tokens_details":{"cached_tokens":0,"cache_write_tokens":0},
				"output_tokens":0,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":0}`, chat.Completion{},
		},
		"everything was said": {
			`,"instructions":"Be kind.","max_output_tokens":5,"temperature":1,"top_p":0.5,"parallel_tool_calls":false,"reasoning":{"effort":"low"},
				"tools":[{"type":"function","name":"f"},{"type":"function","name":"g","parameters":{"type":"object"},"strict":true}],
				"tool_choice":"none","text":{"format":{"type":"json_object"}}`,
			`"status":"incomplete","output":[],"incomplete_details":{"reason":"content_filter"},"instructions":"Be kind.","max_output_tokens":5,"temperature":1,
				"top_p":0.5,"parallel_tool_calls":false,"tools":[{"type":"function","name":"f","description":"","parameters":null,"strict":false},
				{"type":"function","name":"g","description":"","parameters":{"type":"object"},"strict":true}],
				"tool_choice":"none","text":{"format":{"type":"json_object"}},"reasoning":{"effort":"low","summary":null},
				"usage":{"input_tokens":3,"input_tokens_details":{"cached_tokens":0,"cache_write_tokens":0},
				"output_tokens":9,"output_tokens_details":{"reasoning_tokens":7},"total_tokens":12}`,
			chat.Completion{
				Choices: []chat.Choice{{FinishReason: "content_filter", Message: chat.AnswerMessage{Content: new("")}}},
				Usage:   chat.Usage{PromptTokens: 3, CompletionTokens: 9, Unknown: []byte(`{"completion_tokens_details":{"reasoning_tokens":7}}`)},
			},
		},
	} {
		t.Run(name, func(t *testing.T) {
			_, asked := read(t, `{"model":"m","input":"Hi"`+test.asked+`}`)
			answer := Answer{ID: "1", Model: "ours", Asked: asked}
			var got map[string]any
			if err := json.Unmarshal(answer.WriteWhole(test.answer), &got); err != nil {
				t.Fatal(err)
			}
			got["created_at"] = 0 // now
			sameJSON(t, string(write(got)), `{`+always+`,`+test.expected+`}`)
		})
	}
}

// Every item has a number of its own in its id, and "completed" only stands there when it is.
func TestTheItemsOfAStream(t *testing.T) {
	answer := newAnswer()
	var got []string
	for _, piece := range pieces {
		for _, event := range answer.Write(piece) {
			var told struct {
				Item struct {
					ID     string `json:"id"`
					Status string `json:"status"`
				} `json:"item"`
				Part struct {
					Type string `json:"type"`
				} `json:"part"`
				Logs *[]any `json:"logprobs"`
			}
			if err := json.Unmarshal(event.Data, &told); err != nil {
				t.Fatal(err)
			}
			switch event.Type {
			case "response.output_item.added", "response.output_item.done":
				got = append(got, told.Item.ID+" "+told.Item.Status)
			case "response.content_part.added":
				got = append(got, told.Part.Type)
			case "response.output_text.delta", "response.reasoning_text.delta": // only a text has the field, and programs look for it
				if (told.Logs != nil) != (event.Type == "response.output_text.delta") {
					t.Errorf("%s: %s", event.Type, event.Data)
				}
			}
		}
	}
	expected := []string{
		"rs_1_0 in_progress", "reasoning_text", "rs_1_0 completed", "msg_1_1 in_progress", "output_text", "msg_1_1 completed",
		"fc_1_2 in_progress", "fc_1_2 completed", "ctc_1_3 in_progress", "ctc_1_3 completed",
	}
	if !reflect.DeepEqual(got, expected) {
		t.Errorf("got %q", got)
	}
}
