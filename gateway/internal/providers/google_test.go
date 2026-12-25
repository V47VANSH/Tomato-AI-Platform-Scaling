package providers

import (
	"encoding/json/v2"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestCallsOfOtherModelsGetTheNoteThatGoogleWants(t *testing.T) {
	const (
		theirs = `{"function":{"arguments":"{}","name":"read"},"id":"1","type":"function"}`
		noted  = `{"extra_content":{"google":{"thought_signature":"skip_thought_signature_validator"}},"function":{"arguments":"{}","name":"read"},"id":"1","type":"function"}`
		own    = `{"extra_content":{"google":{"thought_signature":"abc"}},"id":"2"}`
	)
	message := func(calls string) string { return `{"role":"assistant","content":null,"tool_calls":[` + calls + `]}` }
	cases := []struct{ name, address, message, expected string }{
		{"a call of another model", googleAddress + "v1beta/openai", message(theirs), message(noted)},
		{"only the first of several", googleAddress, message(theirs + "," + theirs), message(noted + "," + theirs)},
		{"its own call", googleAddress, message(own + "," + theirs), message(own + "," + theirs)},
		{"no call", googleAddress, `{"role":"user","content":"Hello","name":"asha"}`, `{"role":"user","content":"Hello","name":"asha"}`},
		{"an empty list", googleAddress, message(""), message("")},
		{"not a call at all", googleAddress, message("null"), message("null")},
		{"another provider", "https://api.example/v1", message(theirs), message(theirs)},
		{"an address that only looks alike", "https://generativelanguage.googleapis.com.example/", message(theirs), message(theirs)},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			var asked chat.Message
			if err := json.Unmarshal([]byte(testCase.message), &asked); err != nil {
				t.Fatal(err)
			}
			messages := []chat.Message{asked}
			for _, one := range []struct {
				message  chat.Message
				expected string
			}{{addMissingNotes(testCase.address, messages)[0], testCase.expected}, {messages[0], testCase.message}} {
				if sent, err := json.Marshal(one.message); err != nil || string(sent) != one.expected {
					t.Errorf("got      %s\nexpected %s (%v)", sent, one.expected, err)
				}
			}
		})
	}
}
