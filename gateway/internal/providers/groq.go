package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

const groqAddress = "https://api.groq.com/"

// refusedByGroq are fields that an answer has and that Groq does not take back in a question. "channel" is its own; the
// others come from OpenAI, DeepSeek, OpenRouter and Google.
var refusedByGroq = []string{
	"channel", "refusal", "annotations", "audio", "reasoning_content", "reasoning_details", "extra_content",
}

// removeRefusedFields lets a caller send an earlier answer back as it came. Programs do that with each tool call, and Groq
// refuses the whole conversation because of one such field. It changes nothing for other providers: DeepSeek, for one,
// wants its "reasoning_content" back. The caller's own messages stay as they are, for the next attempt.
func removeRefusedFields(address string, messages []chat.Message) []chat.Message {
	if !strings.HasPrefix(address, groqAddress) {
		return messages
	}
	accepted := slices.Clone(messages)
	for position, message := range accepted {
		var fields map[string]jsontext.Value
		if message.Role != "assistant" || json.Unmarshal(message.Unknown, &fields) != nil {
			continue
		}
		before := len(fields)
		for name, value := range fields {
			// OpenAI's library also writes fields that are empty, such as "function_call": null.
			if slices.Contains(refusedByGroq, name) || value.Kind() == 'n' {
				delete(fields, name)
			}
		}
		if len(fields) < before {
			accepted[position].Unknown = asSortedJSON(fields)
		}
	}
	return accepted
}

// asSortedJSON writes the fields always in the same order, so that a provider's cache knows the conversation again.
func asSortedJSON(fields map[string]jsontext.Value) jsontext.Value {
	text, err := json.Marshal(fields, json.Deterministic(true))
	if err != nil {
		panic(err) // JSON that was read before can always be written
	}
	return text
}
