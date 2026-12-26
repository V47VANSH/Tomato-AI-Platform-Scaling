package guardrails

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func readRequest(t *testing.T, body string) chat.Request {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	return request
}

func write(t *testing.T, value any) string {
	t.Helper()
	text, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return string(text)
}

// hide returns the request as a provider would get it.
func hide(t *testing.T, body string) (string, *Hidden) {
	t.Helper()
	clean, hidden, err := HidePersonalData(readRequest(t, body))
	if err != nil {
		t.Fatal(err)
	}
	return write(t, clean), hidden
}

// userSays puts a content, given as JSON, into the smallest request.
func userSays(content string) string {
	return `{"model":"auto","messages":[{"role":"user","content":` + content + `}]}`
}

func TestPersonalDataIsHiddenEverywhereInARequest(t *testing.T) {
	cases := []struct{ name, body, expected string }{
		{"in a text", userSays(`"call 9876543210"`), userSays(`"call [PHONE_1]"`)},
		{"in one of several parts", userSays(`[{"type":"text","text":"I am asha@example.com"}]`), userSays(`[{"type":"text","text":"I am [EMAIL_1]"}]`)},
		{"behind a JSON escape", userSays(`"call \u0039876543210"`), userSays(`"call [PHONE_1]"`)},
		{"in the user field", `{"model":"auto","messages":[{"role":"user","content":"hi"}],"user":"asha@example.com"}`,
			`{"model":"auto","messages":[{"role":"user","content":"hi"}],"user":"[EMAIL_1]"}`},
		{"in the name of a field", `{"model":"auto","messages":[{"role":"user","content":"hi"}],"metadata":{"asha@example.com":"x"}}`,
			`{"model":"auto","messages":[{"role":"user","content":"hi"}],"metadata":{"[EMAIL_1]":"x"}}`},
		{"in the description of a tool", `{"model":"auto","messages":[{"role":"user","content":"hi"}],"tools":[{"type":"function","function":{"name":"f","description":"ask asha@example.com"}}]}`,
			`{"model":"auto","messages":[{"role":"user","content":"hi"}],"tools":[{"type":"function","function":{"name":"f","description":"ask [EMAIL_1]"}}]}`},
		{"in a schema", `{"model":"auto","messages":[{"role":"user","content":"hi"}],"response_format":{"type":"json_schema","json_schema":{"name":"asha@example.com"}}}`,
			`{"model":"auto","messages":[{"role":"user","content":"hi"}],"response_format":{"type":"json_schema","json_schema":{"name":"[EMAIL_1]"}}}`},
		{"in the arguments of a tool call, as a text", earlierCall(`{\"phone\":\"9876543210\"}`), earlierCall(`{\"phone\":\"[PHONE_1]\"}`)},
		{"in the arguments of a tool call, as a number", earlierCall(`{\"phone\":9876543210,\"count\":2}`), earlierCall(`{\"phone\":\"[PHONE_1]\",\"count\":2}`)},
		{"in arguments that are not JSON", earlierCall(`{phone 9876543210}`), earlierCall(`{phone [PHONE_1]}`)},
		{"in JSON that is only a text", userSays(`"{ \"phone\": 9876543210 }"`), userSays(`"{ \"phone\": [PHONE_1] }"`)},
		{"behind the word data", userSays(`"data: 9876543210"`), userSays(`"data: [PHONE_1]"`)},
		{"behind the word base64", userSays(`"x;base64, 9876543210"`), userSays(`"x;base64, [PHONE_1]"`)},
		{"the same value twice, another one once", userSays(`"9876543210, 6123456789, 9876543210"`), userSays(`"[PHONE_1], [PHONE_2], [PHONE_1]"`)},
		{"a setting that looks like a number of a person", `{"model":"auto","messages":[{"role":"user","content":"asha@example.com"}],"seed":9876543210}`,
			`{"model":"auto","messages":[{"role":"user","content":"[EMAIL_1]"}],"seed":9876543210}`},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if clean, _ := hide(t, testCase.body); clean != testCase.expected {
				t.Errorf("got  %s\nnot  %s", clean, testCase.expected)
			}
		})
	}
}

func earlierCall(arguments string) string {
	return `{"model":"auto","messages":[{"role":"assistant","content":null,"tool_calls":[{"id":"call_1","type":"function","function":{"name":"f","arguments":"` + arguments + `"}}]}]}`
}

// The word "phone" stands only in the first message. The other places must be hidden all the same.
func TestAValueThatIsKnownOnceIsHiddenEverywhere(t *testing.T) {
	body := `{"model":"auto","messages":[` +
		`{"role":"tool","content":"found 1234567890"},` +
		`{"role":"user","content":"my phone is 12345 67890"},` +
		`{"role":"assistant","content":null,"tool_calls":[{"id":"c","type":"function","function":{"name":"f","arguments":"{\"to\":1234567890}"}}]},` +
		`{"role":"user","content":"51234567890 is another number"}]}`
	clean, hidden := hide(t, body)
	if strings.Contains(clean, "12345 67890") || strings.Count(clean, "1234567890") != 1 {
		t.Errorf("got %s", clean)
	}
	if !strings.Contains(clean, "51234567890") {
		t.Error("a part of a longer number was replaced")
	}
	if hidden.Counts()[Phone] != 2 {
		t.Errorf("counted %v, although it is written in two ways", hidden.Counts())
	}
}

func TestWhatMustNotBeTouched(t *testing.T) {
	signature := `{"model":"auto","messages":[{"role":"assistant","content":"asha@example.com","extra_content":{"google":{"thought_signature":"x 9876543210 y"}}}]}`
	clean, _ := hide(t, signature)
	if !strings.Contains(clean, `"x 9876543210 y"`) || strings.Contains(clean, "asha") {
		t.Errorf("Google's signature: got %s", clean)
	}

	picture := userSays(`[{"type":"image_url","image_url":{"url":"data:image/png;base64,AB/9876543210/CD"}}]`)
	if clean, hidden := hide(t, picture); clean != picture || !hidden.IsEmpty() {
		t.Errorf("a picture: got %s", clean)
	}

	speech := userSays(`[{"type":"input_audio","input_audio":{"data":"AB/9876543210/CD","format":"wav"}},{"type":"text","text":"a@b.in"}]`)
	if clean, _ := hide(t, speech); !strings.Contains(clean, "AB/9876543210/CD") || strings.Contains(clean, "a@b.in") {
		t.Errorf("speech: got %s", clean)
	}
}

func TestARequestWithoutPersonalDataStaysAsItCame(t *testing.T) {
	body := `{"model":"auto","messages":[{"role":"user","content":"caf\u00e9 1.50e3"}],"seed":1.50,"x":{ "b" : 1 , "a" : 2 }}`
	request := readRequest(t, body)
	clean, hidden, err := HidePersonalData(request)
	if err != nil || !hidden.IsEmpty() || len(hidden.Counts()) != 0 {
		t.Fatalf("got %v and %v", hidden, err)
	}
	if write(t, clean) != write(t, request) {
		t.Errorf("got %s", write(t, clean))
	}
}

func TestTheCallersRequestIsNotChanged(t *testing.T) {
	body := `{"model":"auto","messages":[{"role":"user","content":"a@b.in"}],"tools":[{"x":"a@b.in"}],"response_format":{"type":"text","x":"a@b.in"},"user":"a@b.in"}`
	request := readRequest(t, body)
	before := write(t, request)
	if _, _, err := HidePersonalData(request); err != nil {
		t.Fatal(err)
	}
	if write(t, request) != before {
		t.Errorf("it became %s", write(t, request))
	}
}

func TestCounts(t *testing.T) {
	_, hidden := hide(t, userSays(`"9876543210 9876543210 6123456789 a@b.in ABCDE1234F 1234 5678 9012"`))
	expected := map[Kind]int{Phone: 2, Email: 1, PAN: 1, Aadhaar: 1}
	for kind, count := range expected {
		if hidden.Counts()[kind] != count {
			t.Errorf("%s was counted %d times, not %d", kind, hidden.Counts()[kind], count)
		}
	}
}

// Two different fields would get the same name. Which value belongs to which can then not be said.
func TestTwoFieldsThatWouldBecomeOneAreRefused(t *testing.T) {
	body := `{"model":"auto","messages":[{"role":"user","content":"hi"}],"metadata":{"a@b.in":1,"[EMAIL_1]":2}}`
	if _, _, err := HidePersonalData(readRequest(t, body)); err == nil {
		t.Error("it was accepted")
	} else if strings.Contains(err.Error(), "a@b.in") {
		t.Errorf("the error repeats the address: %v", err)
	}
}

func TestRestoringATextGivesTheOriginal(t *testing.T) {
	hidden := newHidden()
	for _, text := range []string{
		"call 98765 43210 or asha@example.com", "फोन ९८७६५ ४३२१०, [PHONE_9] [ ] [[", "1234 5678 9012", "",
	} {
		hidden.learn(text)
		if restored := hidden.Restore(hidden.hide(text)); restored != text {
			t.Errorf("%q became %q", text, restored)
		}
	}
}

func TestRestoringLeavesWhatIsNotOurs(t *testing.T) {
	hidden := newHidden()
	hidden.placeholderFor(Phone, "9876543210")
	for text, expected := range map[string]string{
		"[PHONE_1]":            "9876543210",
		"[[PHONE_1]]":          "[9876543210]",
		"[PHONE_1](tel:x)":     "9876543210(tel:x)",
		"[PHONE_2] [EMAIL_1]":  "[PHONE_2] [EMAIL_1]",
		"[phone_1] PHONE_1 []": "[phone_1] PHONE_1 []",
		"[PHONE_1":             "[PHONE_1",
		"] [":                  "] [",
	} {
		if restored := hidden.Restore(text); restored != expected {
			t.Errorf("%q became %q, not %q", text, restored, expected)
		}
	}
}

// The original in Anthropic's format goes to the provider, so it must be as clean as our own shapes.
func TestAnOriginalIsCleanedToo(t *testing.T) {
	signature := strings.Repeat("c2lnbmF0dXJl/9876543210/", 4)
	body := `{"metadata":{"user_id":"ravi@example.com"},"messages":[{"role":"assistant","content":[` +
		`{"type":"thinking","signature":"` + signature + `"},` +
		`{"type":"tool_use","input":{"phone":9876543210,"count":3}},` +
		`{"type":"document","source":{"type":"text","data":"call 98765 43210"}}]}]}`
	clean, _, err := HidePersonalData(chat.Request{Original: &chat.Original{Body: jsontext.Value(body)}})
	if err != nil {
		t.Fatal(err)
	}
	expected := `{"metadata":{"user_id":"[EMAIL_1]"},"messages":[{"role":"assistant","content":[` +
		`{"type":"thinking","signature":"` + signature + `"},` +
		`{"type":"tool_use","input":{"phone":"[PHONE_1]","count":3}},` +
		`{"type":"document","source":{"type":"text","data":"call [PHONE_2]"}}]}]}`
	if got := string(clean.Original.Body); got != expected {
		t.Errorf("got\n%s\nexpected\n%s", got, expected)
	}
}

func TestWhatIsACodeAndNoText(t *testing.T) {
	code := strings.Repeat("aB3+", shortestCode/4)
	for _, testCase := range []struct {
		field, text string
		isEncoded   bool
	}{
		{"/messages/0/content/0/source/data", code, true},
		{"/messages/0/content/0/signature", code, true},
		{"/messages/0/content/0/source/data", code[1:], false}, // so short could be a number of a person
		{"/messages/0/content/0/source/data", code + " 98765 43210", false},
		{"/messages/0/content/0/text", code, false},
	} {
		if isEncoded(jsontext.Pointer(testCase.field), testCase.text) != testCase.isEncoded {
			t.Errorf("%s with %d signs: it should be %t", testCase.field, len(testCase.text), testCase.isEncoded)
		}
	}
	for field, isInput := range map[string]bool{
		"/messages/3/content/1/input/phone": true, "/messages/3/content/1/input": true, "/messages/3/content/1": false,
		"/messages/3/content/1/text": false, "/tools/3/content/1/input": false, "/messages/3/other/1/input": false,
	} {
		if isInputOfTool(jsontext.Pointer(field)) != isInput {
			t.Errorf("%s: it should be %t", field, isInput)
		}
	}
}
