package mockprovider

import (
	"crypto/rand"
	"strings"
	"time"
)

// answerText is what the mock provider says, whatever it is asked.
const answerText = "This is a fixed answer from the mock provider."

// longText is the same again and again. With the usual delays it lasts about a minute, which is longer than any test
// waits. So whoever interrupts it always finds it talking.
var longText = answerText + strings.Repeat(" "+answerText, 349) // 3,150 words

// usualText lasts 20 seconds, as long as the capacity plan expects of a real answer. For load tests.
var usualText = answerText + strings.Repeat(" "+answerText, 109) // 990 words

// answer is what the mock provider says. How it is sent is decided elsewhere.
type answer struct {
	id         string
	receivedAt time.Time
	model      string

	// The same words twice: as one message for a plain answer, and in pieces for a streamed one.
	message answerMessage
	pieces  []messagePiece

	finishReason string
	usage        tokenUsage
}

// answerInWords prepares an answer. One word counts as one token, so a test can work out the usage itself.
func answerInWords(chat chatRequest, text string, receivedAt time.Time) answer {
	pieces := splitIntoPieces(text)
	return answer{
		id:           newAnswerID(),
		receivedAt:   receivedAt,
		model:        chat.Model,
		message:      answerMessage{Role: "assistant", Content: &text},
		pieces:       pieces,
		finishReason: "stop",
		usage:        countUsage(chat, len(pieces)),
	}
}

// splitIntoPieces makes one piece per word. Each word keeps the space after it, so the pieces joined together give
// exactly the same text.
func splitIntoPieces(text string) []messagePiece {
	var pieces []messagePiece
	for _, word := range strings.SplitAfter(text, " ") {
		pieces = append(pieces, messagePiece{Content: word})
	}
	pieces[0].Role = "assistant"
	return pieces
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
