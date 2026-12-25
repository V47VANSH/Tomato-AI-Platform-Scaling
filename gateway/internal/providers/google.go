package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Gemini writes a note into each call of a tool, its "thought signature", and refuses a conversation in which one is
// missing. It is missing whenever another model has made the call, and that is usual here: a route may choose Gemini for the
// second step of an agent whose first step was done by somebody else. For this case Google allows a fixed note:
// https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures
const (
	googleAddress  = "https://generativelanguage.googleapis.com/"
	noteForGoogle  = `{"google":{"thought_signature":"skip_thought_signature_validator"}}`
	placeOfTheNote = "extra_content"
)

// messageWithCalls has the tool calls of an earlier answer. Everything else in it stays unread.
type messageWithCalls struct {
	ToolCalls []map[string]jsontext.Value `json:"tool_calls,omitempty"`
	Unknown   jsontext.Value              `json:",embed"`
}

// addMissingNotes changes nothing for other providers. The caller's own messages stay as they are, because the next
// attempt may go to another provider.
func addMissingNotes(address string, messages []chat.Message) []chat.Message {
	if !strings.HasPrefix(address, googleAddress) {
		return messages
	}
	complete := slices.Clone(messages)
	for position, message := range complete {
		var inside messageWithCalls
		if json.Unmarshal(message.Unknown, &inside) != nil || len(inside.ToolCalls) == 0 {
			continue
		}
		// If one answer has several calls, Gemini writes the note only into the first.
		first := inside.ToolCalls[0]
		if _, hasNote := first[placeOfTheNote]; hasNote || first == nil {
			continue
		}
		first[placeOfTheNote] = jsontext.Value(noteForGoogle)
		changed, err := json.Marshal(inside, json.Deterministic(true)) // always in the same order, for the provider's cache
		if err == nil {
			complete[position].Unknown = changed
		}
	}
	return complete
}
