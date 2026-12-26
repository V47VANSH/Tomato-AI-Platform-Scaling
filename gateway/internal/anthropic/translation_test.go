package anthropic

import (
	"encoding/json/jsontext"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func readOne(t *testing.T, body string) chat.Request {
	t.Helper()
	request, problem := ReadQuestion([]byte(body), nil)
	if problem != nil {
		t.Fatal(problem)
	}
	return request
}

func readOpenAI(t *testing.T, body string) chat.Request {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	return request
}

// What a caller of Anthropic's format says, as every other provider gets it.
func TestEachPartOfAMessage(t *testing.T) {
	for name, test := range map[string]struct{ turn, expected string }{
		"a picture with an address": {
			`{"role":"user","content":[{"type":"image","source":{"type":"url","url":"https://x.example/a.png"}}]}`,
			`[{"role":"user","content":[{"type":"image_url","image_url":{"url":"https://x.example/a.png"}}]}]`,
		},
		"a document": {
			`{"role":"user","content":[{"type":"document","title":"bill","source":{"type":"base64","media_type":"application/pdf","data":"AAAA"}}]}`,
			`[{"role":"user","content":[{"type":"file","file":{"filename":"bill","file_data":"data:application/pdf;base64,AAAA"}}]}]`,
		},
		"a document as text": {
			`{"role":"user","content":[{"type":"document","source":{"type":"text","data":"Hello"}}]}`,
			`[{"role":"user","content":"Hello"}]`,
		},
		"a document with an address": {
			`{"role":"user","content":[{"type":"document","source":{"type":"url","url":"https://x.example/a.pdf"}}]}`,
			`[{"role":"user","content":"[A block of the type document was left out, because this model cannot read it]"}]`,
		},
		"a picture from elsewhere": {
			`{"role":"user","content":[{"type":"image","source":{"type":"file","file_id":"f1"}}]}`,
			`[{"role":"user","content":"[A block of the type image was left out, because this model cannot read it]"}]`,
		},
		"something new": {
			`{"role":"user","content":[{"type":"hologram"},{"type":"text","text":"Hello"}]}`,
			`[{"role":"user","content":"[A block of the type hologram was left out, because this model cannot read it]\n\nHello"}]`,
		},
		"an empty message":         {`{"role":"user","content":[]}`, `[{"role":"user","content":""}]`},
		"a word of the system":     {`{"role":"system","content":"Be brief."}`, `[{"role":"system","content":"Be brief."}]`},
		"an answer without a word": {`{"role":"assistant","content":[]}`, `[{"role":"assistant","content":""}]`},
		"only the answer of a tool": {
			`{"role":"user","content":[{"type":"tool_result","tool_use_id":"a","content":"7"}]}`,
			`[{"role":"tool","tool_call_id":"a","content":"7"}]`,
		},
		"a tool answers with a picture": {
			`{"role":"user","content":[{"type":"tool_result","tool_use_id":"a","content":[{"type":"image","source":{"type":"url","url":"u"}}]}]}`,
			`[{"role":"tool","tool_call_id":"a","content":""},{"role":"user","content":[{"type":"image_url","image_url":{"url":"u"}}]}]`,
		},
		"a call without a word": {
			`{"role":"assistant","content":[{"type":"tool_use","id":"a","name":"f","input":{}}]}`,
			`[{"role":"assistant","tool_calls":[{"id":"a","type":"function","function":{"name":"f","arguments":"{}"}}]}]`,
		},
	} {
		t.Run(name, func(t *testing.T) {
			request := readOne(t, `{"model":"m","max_tokens":9,"messages":[`+test.turn+`]}`)
			sameJSON(t, written(t, request.Messages), test.expected)
		})
	}
}

func TestEachSettingOfAQuestion(t *testing.T) {
	const aTool = `,"tools":[{"type":"custom","name":"f"}]`
	const hasTheTool = `,"tools":[{"type":"function","function":{"name":"f"}}]`
	for name, test := range map[string]struct{ asked, expected string }{
		"nothing":                 {``, ``},
		"a text for the system":   {`,"system":"x-anthropic-billing-header: v=1;"`, ``},
		"a choice without tools":  {`,"tool_choice":{"type":"any"}`, ``},
		"tools without a choice":  {aTool, hasTheTool},
		"a tool that is named":    {aTool + `,"tool_choice":{"type":"tool","name":"f"}`, hasTheTool + `,"tool_choice":{"type":"function","function":{"name":"f"}}`},
		"no tool":                 {aTool + `,"tool_choice":{"type":"none"}`, hasTheTool + `,"tool_choice":"none"`},
		"only how hard to think":  {`,"output_config":{"effort":"low"}`, ``},
		"a form that is not JSON": {`,"output_config":{"format":{"type":"poem"}}`, ``},
		"a form": {
			`,"output_config":{"format":{"type":"json_schema","schema":{"type":"object"}}}`,
			`,"response_format":{"type":"json_schema","json_schema":{"name":"answer","strict":true,"schema":{"type":"object"}}}`,
		},
	} {
		t.Run(name, func(t *testing.T) {
			request := readOne(t, `{"model":"m","max_tokens":9,"messages":[{"role":"user","content":"Hi"}]`+test.asked+`}`)
			sameJSON(t, written(t, request), `{"model":"m","max_completion_tokens":9,"messages":[{"role":"user","content":"Hi"}]`+test.expected+`}`)
		})
	}
}

func TestASystemThatCannotBeRead(t *testing.T) {
	_, problem := ReadQuestion([]byte(`{"model":"m","max_tokens":9,"system":7,"messages":[{"role":"user","content":"Hi"}]}`), nil)
	if problem == nil || !strings.HasPrefix(problem.Message, "system: ") {
		t.Errorf("got %v", problem)
	}
}

// What a caller of OpenAI's format says, as a provider with Anthropic's format gets it.
func TestEachSettingForAnthropic(t *testing.T) {
	const aTool = `,"tools":[{"type":"function","function":{"name":"f"}}]`
	const hasTheTool = `,"tools":[{"name":"f","input_schema":{"type":"object"}}],"tool_choice":`
	for name, test := range map[string]struct{ asked, expected string }{
		"one answer":              {`,"n":1`, `,"max_tokens":16000`},
		"the longest answer":      {`,"max_completion_tokens":5,"max_tokens":7`, `,"max_tokens":5`},
		"its older name":          {`,"max_tokens":7`, `,"max_tokens":7`},
		"several words to end at": {`,"stop":["A","B"]`, `,"max_tokens":16000,"stop_sequences":["A","B"]`},
		"an empty word to end at": {`,"stop":""`, `,"max_tokens":16000`},
		"any JSON": {
			`,"response_format":{"type":"json_object"}`,
			`,"max_tokens":16000,"system":[{"type":"text","text":"Answer with one JSON object and nothing else."}]`,
		},
		"a plain text":             {`,"response_format":{"type":"text"}`, `,"max_tokens":16000`},
		"tools":                    {aTool, `,"max_tokens":16000` + hasTheTool + `{"type":"auto"}`},
		"no tool":                  {aTool + `,"tool_choice":"none"`, `,"max_tokens":16000` + hasTheTool + `{"type":"none"}`},
		"some tool":                {aTool + `,"tool_choice":"required"`, `,"max_tokens":16000` + hasTheTool + `{"type":"any"}`},
		"a choice without a name":  {aTool + `,"tool_choice":{"type":"function","function":{}}`, `,"max_tokens":16000` + hasTheTool + `{"type":"auto"}`},
		"one tool after the other": {aTool + `,"parallel_tool_calls":false`, `,"max_tokens":16000` + hasTheTool + `{"type":"auto","disable_parallel_tool_use":true}`},
	} {
		t.Run(name, func(t *testing.T) {
			body, err := WriteQuestion(readOpenAI(t, `{"model":"m","messages":[{"role":"user","content":"Hi"}]`+test.asked+`}`))
			if err != nil {
				t.Fatal(err)
			}
			sameJSON(t, string(body), `{"model":"m","stream":true,"messages":[{"role":"user","content":[{"type":"text","text":"Hi"}]}]`+test.expected+`}`)
		})
	}
}

func TestEachPartForAnthropic(t *testing.T) {
	for name, test := range map[string]struct{ part, expected string }{
		"a document": {
			`{"type":"file","file":{"filename":"bill","file_data":"data:application/pdf;base64,AAAA"}}`,
			`{"type":"document","title":"bill","source":{"type":"base64","media_type":"application/pdf","data":"AAAA"}}`,
		},
		"a picture": {
			`{"type":"image_url","image_url":{"url":"data:image/png;base64,AAAA"}}`,
			`{"type":"image","source":{"type":"base64","media_type":"image/png","data":"AAAA"}}`,
		},
		"no picture":              {`{"type":"image_url"}`, ``},
		"no document":             {`{"type":"file"}`, ``},
		"a document of elsewhere": {`{"type":"file","file":{"file_id":"f1"}}`, ``},
		"another part with a file": {
			`{"type":"video","file":{"file_data":"data:application/pdf;base64,AAAA"}}`, ``,
		},
		"another part with a picture": {`{"type":"video","image_url":{"url":"u"}}`, ``},
	} {
		t.Run(name, func(t *testing.T) {
			body, err := WriteQuestion(readOpenAI(t, `{"model":"m","messages":[{"role":"user","content":[`+test.part+`]}]}`))
			if test.expected == "" {
				if err == nil {
					t.Errorf("it was written: %s", body)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			sameJSON(t, string(body), `{"model":"m","stream":true,"max_tokens":16000,"messages":[{"role":"user","content":[`+test.expected+`]}]}`)
		})
	}
}

func TestWhatIsNoToolAndNoForm(t *testing.T) {
	for name, asked := range map[string]string{
		"no function":              `"tools":[{"type":"function"}]`,
		"a word":                   `"tools":["f"]`,
		"a form without content":   `"response_format":{"type":"json_schema","json_schema":{"name":"x"}}`,
		"a form that is a word":    `"response_format":{"type":"json_schema","json_schema":"x"}`,
		"settings of a wrong type": `"n":"two"`,
	} {
		request := readOpenAI(t, `{"model":"m","messages":[{"role":"user","content":"Hi"}],`+asked+`}`)
		if body, err := WriteQuestion(request); err == nil {
			t.Errorf("%s: it was written: %s", name, body)
		}
		if body, err := WriteCount(request); err == nil {
			t.Errorf("%s: it was written, to be counted: %s", name, body)
		}
	}
}

// Whoever only counts asks for no answer, so nothing may be said about its length or its stream.
func TestAQuestionThatIsOnlyCounted(t *testing.T) {
	const hello = `"messages":[{"role":"user","content":[{"type":"text","text":"Hi"}]}]`
	for name, request := range map[string]chat.Request{
		"in OpenAI's format":    readOpenAI(t, `{"model":"m","max_tokens":7,"stream":true,`+hello+`}`),
		"in Anthropic's format": {Model: "m", Original: &chat.Original{Body: jsontext.Value(`{"model":"other","stream":true,` + hello + `}`)}},
	} {
		body, err := WriteCount(request)
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		sameJSON(t, string(body), `{"model":"m",`+hello+`}`)
	}
}

func TestAWholeAnswer(t *testing.T) {
	choice := func(text, arguments, reason string) []chat.Choice {
		message := chat.AnswerMessage{Content: &text}
		if arguments != "-" {
			message.ToolCalls = []chat.ToolCall{{ID: "a", Function: chat.CalledFunction{Name: "f", Arguments: arguments}}}
		}
		return []chat.Choice{{Message: message, FinishReason: reason}}
	}
	call := func(input string) string { return `[{"type":"tool_use","id":"a","name":"f","input":` + input + `}]` }
	for name, test := range map[string]struct {
		choices          []chat.Choice
		content, because string
	}{
		"a text":                       {choice("Hello", "-", "stop"), `[{"type":"text","text":"Hello"}]`, "end_turn"},
		"too long":                     {choice("Hel", "-", "length"), `[{"type":"text","text":"Hel"}]`, "max_tokens"},
		"refused":                      {choice("", "-", "content_filter"), `[]`, "refusal"},
		"without a text":               {[]chat.Choice{{FinishReason: "stop"}}, `[]`, "end_turn"},
		"no answer at all":             {nil, `[]`, "end_turn"},
		"a call":                       {choice("", `{"id":7}`, "tool_calls"), call(`{"id":7}`), "tool_use"},
		"a call without arguments":     {choice("", ``, "tool_calls"), call(`{}`), "tool_use"},
		"a call that is no JSON":       {choice("", `{"id"`, "tool_calls"), call(`{"invalid_arguments":"{\"id\""}`), "tool_use"},
		"a call with a list, not JSON": {choice("", `[7]`, "tool_calls"), call(`{"invalid_arguments":"[7]"}`), "tool_use"},
	} {
		t.Run(name, func(t *testing.T) {
			answer := chat.Completion{ID: "1", Choices: test.choices, Usage: chat.Usage{PromptTokens: 5, CompletionTokens: 2}}
			sameJSON(t, string(WriteAnswer(answer, "ours")), `{"id":"1","type":"message","role":"assistant","model":"ours","stop_sequence":null,
				"content":`+test.content+`,"stop_reason":"`+test.because+`",
				"usage":{"input_tokens":5,"cache_creation_input_tokens":0,"cache_read_input_tokens":0,"output_tokens":2}}`)
		})
	}
	if got := WriteAnswer(chat.Completion{Original: jsontext.Value(`{"id":"theirs"}`)}, "ours"); string(got) != `{"id":"theirs"}` {
		t.Errorf("the original is changed: %s", got)
	}
}

// Each block has its number. A caller puts the pieces together by it.
func TestTheBlocksOfAStreamAreNumbered(t *testing.T) {
	writer := Writer{Model: "ours"}
	piece := func(delta chat.Delta) chat.Chunk { return chat.Chunk{Choices: []chat.ChunkChoice{{Delta: delta}}} }
	call := func(number *int, id, arguments string) chat.Chunk {
		return piece(chat.Delta{ToolCalls: []chat.ToolCall{{Index: number, ID: id, Function: chat.CalledFunction{Name: "f", Arguments: arguments}}}})
	}
	var got []string
	for _, next := range []chat.Chunk{
		piece(chat.Delta{Content: new("Hello")}), call(new(0), "a", "{}"), call(new(1), "b", "{"), call(new(1), "", "}"),
		piece(chat.Delta{Content: new("")}), {Usage: &chat.Usage{}},
	} {
		for _, event := range writer.Write(next) {
			if index, isNumbered := readFields(event.Data)["index"]; isNumbered {
				got = append(got, strings.TrimPrefix(event.Type, "content_block_")+string(index))
			}
		}
	}
	if expected := "start0 delta0 stop0 start1 delta1 stop1 start2 delta2 delta2 stop2"; strings.Join(got, " ") != expected {
		t.Errorf("got %s", strings.Join(got, " "))
	}

	// Some providers do not number their calls. Then it is the first.
	unnumbered := Writer{}
	if events := unnumbered.Write(call(nil, "a", "{}")); len(events) != 3 {
		t.Errorf("got %d events", len(events))
	}
}

// A guardrail changes the text in our piece. The caller must get that one, and not the text in the provider's event.
func TestAChangedTextReachesTheCaller(t *testing.T) {
	event := func(kind, data, text string, isEnd bool) *chat.OriginalEvent {
		return &chat.OriginalEvent{Type: kind, Data: jsontext.Value(data), Text: text, EndsText: isEnd}
	}
	const said = `{"type":"content_block_delta","index":2,"delta":{"type":"text_delta","text":"9876543210"}}`
	const end = `{"type":"content_block_stop","index":2}`
	call := []chat.ToolCall{{Function: chat.CalledFunction{Arguments: `{"a":1}`}}}
	for name, test := range map[string]struct {
		original *chat.OriginalEvent
		delta    chat.Delta
		expected string
	}{
		"nothing is changed": {event(blockDelta, said, "9876543210", false), chat.Delta{Content: new("9876543210")}, said},
		"a number is hidden": {
			event(blockDelta, said, "9876543210", false), chat.Delta{Content: new("[PHONE]")}, strings.Replace(said, "9876543210", "[PHONE]", 1),
		},
		"all of it is held back": {event(blockDelta, said, "9876543210", false), chat.Delta{Content: new("")}, strings.Replace(said, "9876543210", "", 1)},
		"another kind of piece":  {event(blockDelta, `{"index":2}`, "", false), chat.Delta{}, `{"index":2}`},
		"the end":                {event(blockStop, end, "", true), chat.Delta{}, end},
		"the rest comes before the end": {
			event(blockStop, end, "", true), chat.Delta{Content: new("[PHONE]")}, strings.Replace(said, "9876543210", "[PHONE]", 1) + "," + end,
		},
		"the rest of a thought": {
			event(blockStop, end, "", true), chat.Delta{Reasoning: "so"},
			`{"type":"content_block_delta","index":2,"delta":{"type":"thinking_delta","thinking":"so"}},` + end,
		},
		"the rest of a call": {
			event(blockStop, end, "", true), chat.Delta{ToolCalls: call},
			`{"type":"content_block_delta","index":2,"delta":{"type":"input_json_delta","partial_json":"{\"a\":1}"}},` + end,
		},
	} {
		t.Run(name, func(t *testing.T) {
			var data []string
			for _, event := range (&Writer{}).Write(chat.Chunk{Original: test.original, Choices: []chat.ChunkChoice{{Delta: test.delta}}}) {
				data = append(data, string(event.Data))
			}
			sameJSON(t, "["+strings.Join(data, ",")+"]", "["+test.expected+"]")
		})
	}
}

func TestEventsThatSayNothing(t *testing.T) {
	for _, data := range []string{`{`, `{}`, `{"message":"no type"}`} {
		if _, _, err := (&Reader{}).Read([]byte(data)); err == nil {
			t.Errorf("%s is taken for an event", data)
		}
	}
	reader := Reader{KeepsOriginals: true}
	for _, test := range []struct {
		data    string
		choices int
		isEnd   bool
	}{
		{`{"type":"ping"}`, 0, false},
		{`{"type":"content_block_start","index":0,"content_block":{"type":"server_tool_use","name":"web_search"}}`, 0, false},
		{`{"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{}"}}`, 0, false}, // runs at Anthropic
		{`{"type":"content_block_stop","index":0}`, 1, true},
		{`{"type":"content_block_start","index":1,"content_block":{"type":"tool_use","name":"f"}}`, 1, false},
		{`{"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":""}}`, 0, false},
	} {
		piece, isUseful, err := reader.Read([]byte(test.data))
		if err != nil || !isUseful || len(piece.Choices) != test.choices || piece.Original.EndsText != test.isEnd {
			t.Errorf("%s: %+v, %t, %v", test.data, piece, isUseful, err)
		}
	}
}

// A connection can break in the middle. What has arrived is still put together, without a mistake of our own.
func TestAMessageWithPartsMissing(t *testing.T) {
	var whole Whole
	if whole.Message() != nil {
		t.Error("nothing is taken for a message")
	}
	add := func(kind, data string) { whole.Add(chat.OriginalEvent{Type: kind, Data: jsontext.Value(data)}) }
	add(blockDelta, `{"delta":{"type":"text_delta","text":"lost"}}`)
	add(messageStart, `{"message":{"id":"1"}}`)
	add(blockStart, `{"content_block":{"type":"tool_use","input":{}}}`)
	add(blockDelta, `{"delta":{"type":"input_json_delta","partial_json":"{\"id\""}}`)
	add(blockStart, `{"content_block":{"type":"text","text":"A"}}`)
	add(blockDelta, `{"delta":{"type":"text_delta","text":"B"}}`)
	add(blockStart, `{"content_block":{"type":"tool_use","input":{}}}`)
	sameJSON(t, string(whole.Message()), `{"id":"1","content":[{"type":"tool_use","input":{}},{"type":"text","text":"AB"},{"type":"tool_use","input":{}}]}`)
}

func TestWhatWentWrongInTheWordsOfTheFormat(t *testing.T) {
	for status, expected := range map[int]string{
		http.StatusBadRequest: "invalid_request_error", http.StatusUnauthorized: "authentication_error",
		http.StatusForbidden: "permission_error", http.StatusNotFound: "not_found_error",
		http.StatusTooManyRequests: "rate_limit_error", http.StatusInternalServerError: "api_error",
	} {
		if got := WriteError(&chat.Error{Status: status, Message: "ours"}, "r1"); got.Error.Type != expected || got.Error.Message != "ours" {
			t.Errorf("%d: got %+v", status, got.Error)
		}
		// Back again. "api_error" in the middle of an answer is a mistake of the provider.
		if got := (&ProviderError{Type: expected}).StatusOf(); got != status {
			t.Errorf("%s: got %d", expected, got)
		}
	}
	quoted := WriteError(&chat.Error{Status: http.StatusBadRequest, Message: "ours", Quote: "theirs"}, "r1")
	if quoted.Error.Message != "theirs" {
		t.Errorf("the words of the provider are lost: %+v", quoted.Error)
	}
}
