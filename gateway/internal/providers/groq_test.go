package providers

import (
	"encoding/json/v2"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestGroqGetsAnEarlierAnswerWithoutTheFieldsItRefuses(t *testing.T) {
	const (
		address = groqAddress + "openai/v1"
		call    = `"tool_calls":[{"function":{"arguments":"{}","name":"read"},"id":"1","type":"function"}]`
		clean   = `{"role":"assistant","content":null,` + call + `}`
	)
	answer := func(fields string) string { return `{"role":"assistant","content":null,` + fields + call + `}` }
	cases := []struct{ name, address, message, expected string }{
		{"its own answer", address, answer(`"reasoning":"We need","channel":"analysis",`), answer(`"reasoning":"We need",`)},
		{"an answer of OpenAI", address, answer(`"refusal":null,"annotations":[],"audio":null,"function_call":null,`), clean},
		{"a refusal with words", address, answer(`"refusal":"No.",`), clean},
		{"an answer of DeepSeek", address, answer(`"reasoning_content":"We need",`), clean},
		{"an answer of OpenRouter", address, answer(`"reasoning_details":[{"text":"We need"}],`), clean},
		{"an answer of Gemma", address, answer(`"extra_content":{"google":{"thought":true}},`), clean},
		{"no call, written as null", address, `{"role":"assistant","content":"Hi","tool_calls":null}`, `{"role":"assistant","content":"Hi"}`},
		{"nothing to remove, so the order stays", address, `{"role":"assistant","content":"Hi","z":1,"a":2}`, `{"role":"assistant","content":"Hi","z":1,"a":2}`},
		{"no other fields", address, `{"role":"assistant","content":"Hi"}`, `{"role":"assistant","content":"Hi"}`},
		{"a question, where such a field is the caller's mistake", address, `{"role":"user","content":"Hi","channel":"x"}`, `{"role":"user","content":"Hi","channel":"x"}`},
		{"another provider", "https://api.deepseek.com", answer(`"reasoning_content":"We need",`), answer(`"reasoning_content":"We need",`)},
		{"an address that only looks alike", "https://api.groq.com.example/", answer(`"channel":"analysis",`), answer(`"channel":"analysis",`)},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			var asked chat.Message
			if err := json.Unmarshal([]byte(testCase.message), &asked); err != nil {
				t.Fatal(err)
			}
			messages := []chat.Message{asked}
			sent := removeRefusedFields(testCase.address, messages)
			for _, one := range []struct {
				message  chat.Message
				expected string
			}{{sent[0], testCase.expected}, {messages[0], testCase.message}} {
				if text, err := json.Marshal(one.message); err != nil || string(text) != one.expected {
					t.Errorf("got      %s\nexpected %s (%v)", text, one.expected, err)
				}
			}
		})
	}
}

// The adapter has to use it, and the caller's request has to stay whole for the next provider.
func TestTheAdapterSendsGroqNoRefusedFields(t *testing.T) {
	connection := saying(wholeAnswer)
	provider := connect(connection)
	provider.account.BaseURL = groqAddress + "openai/v1"
	request := question(t)
	if err := json.Unmarshal([]byte(`{"role":"assistant","content":"Hi","channel":"final"}`), &request.Messages[0]); err != nil {
		t.Fatal(err)
	}

	if _, err := askForWhole(t.Context(), provider, request); err != nil {
		t.Fatal(err)
	}

	if strings.Contains(connection.askedBody, "channel") {
		t.Errorf("sent %s", connection.askedBody)
	}
	if !strings.Contains(string(request.Messages[0].Unknown), "channel") {
		t.Error("the caller's own request was changed")
	}
}
