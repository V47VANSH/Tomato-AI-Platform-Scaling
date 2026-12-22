package mockprovider

import (
	"crypto/rand"
	"strings"
	"time"
)

// answerText is what the mock provider always says.
const answerText = "This is a fixed answer from the mock provider."

// answer is what the mock provider says. How it is sent is decided elsewhere.
type answer struct {
	id           string
	receivedAt   time.Time
	model        string
	message      answerMessage
	finishReason string
	usage        tokenUsage
}

// answerInWords prepares the fixed answer. One word counts as one token, so a test can work out the usage itself.
func answerInWords(chat chatRequest, receivedAt time.Time) answer {
	return answer{
		id:           newAnswerID(),
		receivedAt:   receivedAt,
		model:        chat.Model,
		message:      answerMessage{Role: "assistant", Content: answerText},
		finishReason: "stop",
		usage:        countUsage(chat, len(strings.Fields(answerText))),
	}
}

// newAnswerID returns an id that is different every time, such as "chatcmpl-mock-4YQ2…".
func newAnswerID() string {
	return "chatcmpl-mock-" + rand.Text()
}

func countUsage(chat chatRequest, completionTokens int) tokenUsage {
	promptTokens := 0
	for _, message := range chat.Messages {
		promptTokens += len(strings.Fields(message.text())) // Fields splits at spaces, like split() in Python
	}

	return tokenUsage{
		PromptTokens:     promptTokens,
		CompletionTokens: completionTokens,
		TotalTokens:      promptTokens + completionTokens,
	}
}
