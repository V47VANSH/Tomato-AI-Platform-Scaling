package mockprovider

import (
	"encoding/json"
	"testing"
)

func TestOneWordIsOneToken(t *testing.T) {
	cases := []struct {
		name         string
		messages     string
		promptTokens int
	}{
		{"one message", `[{"role": "user", "content": "Where is my order?"}]`, 4},
		{"all messages count", `[{"role": "system", "content": "Be kind"}, {"role": "user", "content": "Hi"}]`, 3},
		{"text in parts", `[{"role": "user", "content": [{"type": "text", "text": "Two words"}, {"type": "image_url"}]}]`, 2},
		{"no content", `[{"role": "assistant", "content": null}, {"role": "assistant"}]`, 0},
	}

	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			var chat chatRequest
			if err := json.Unmarshal([]byte(testCase.messages), &chat.Messages); err != nil {
				t.Fatal(err)
			}

			expected := tokenUsage{PromptTokens: testCase.promptTokens, CompletionTokens: 9, TotalTokens: testCase.promptTokens + 9}
			if counted := countUsage(chat, 9); counted != expected {
				t.Errorf("got %+v, expected %+v", counted, expected)
			}
		})
	}
}
