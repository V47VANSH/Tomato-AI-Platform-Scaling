package pipeline

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/tasks"
)

// longestText is how much of a question, and of an answer, a trace keeps. More would make the traces of one team with long
// documents larger than those of all others together.
const longestText = 16 << 10 // 16 KB

// asked is the question as a trace shows it.
type asked struct {
	Task           chat.Task      `json:"task,omitzero"` // empty: a chat
	Messages       []chat.Message `json:"messages"`      // the last ones, if there is no room for all
	Tools          int            `json:"tools,omitzero"`
	ResponseFormat string         `json:"response_format,omitzero"`
	Temperature    *float64       `json:"temperature,omitzero"`
	MaxTokens      *int           `json:"max_tokens,omitzero"`
	IsCut          bool           `json:"is_cut,omitzero"`
}

// describeQuestion expects a request without personal data. It begins with the last message, because that one says what
// the caller wants now.
func describeQuestion(request chat.Request) jsontext.Value {
	shown := asked{Task: request.Task, Messages: []chat.Message{}, Tools: len(request.Tools), Temperature: request.Temperature, MaxTokens: request.MaxTokens}
	switch {
	case request.Call != nil:
		request.Messages = []chat.Message{describeCall(request.Model, *request.Call)}
	case request.Task != "":
		request.Messages = tasks.Messages(request)
	}
	request = guardrails.WithoutSecrets(request) // before it is cut, because half a key looks like nothing
	if request.MaxCompletionTokens != nil {
		shown.MaxTokens = request.MaxCompletionTokens
	}
	if request.ResponseFormat != nil {
		shown.ResponseFormat = request.ResponseFormat.Type
	}

	const namesAndQuotes = 32 // {"role":"assistant","content":…}
	room := longestText
	for _, message := range slices.Backward(request.Messages) {
		size := len(message.Role) + len(message.Content) + len(message.Unknown) + namesAndQuotes
		if size > room {
			shown.IsCut = true
			if room > namesAndQuotes {
				shown.Messages = append(shown.Messages, say(message.Role, beginningOf(string(message.Content), room-namesAndQuotes)))
			}
			break
		}
		room -= size
		shown.Messages = append(shown.Messages, message)
	}
	slices.Reverse(shown.Messages)
	return write(shown)
}

// said collects the beginning of an answer while it goes by.
type said struct {
	text   strings.Builder
	calls  strings.Builder // get_order {"id": 5}
	isCut  bool
	finish string // why it ended. Empty: the provider has not said
}

func (said *said) add(delta chat.Delta) {
	if delta.Content != nil {
		said.write(&said.text, *delta.Content)
	}
	for _, call := range delta.ToolCalls {
		if call.Function.Name != "" { // the first piece of a call has its name
			if said.calls.Len() > 0 {
				said.write(&said.calls, "\n")
			}
			said.write(&said.calls, call.Function.Name+" ")
		}
		said.write(&said.calls, call.Function.Arguments)
	}
}

func (said *said) write(into *strings.Builder, text string) {
	room := longestText - said.text.Len() - said.calls.Len()
	if said.isCut || len(text) > room {
		text = beginningOf(text, max(room, 0))
		if said.isCut {
			text = "" // nothing comes after a gap
		}
		said.isCut = true
	}
	into.WriteString(text)
}

// describe returns the answer as a trace shows it. hide removes personal data and secrets: also a model can say a phone number that
// nobody has asked about.
func (said *said) describe(hide func(string) string) jsontext.Value {
	text, calls := said.text.String(), said.calls.String()
	if said.isCut { // the cut can be in the middle of a number, and nobody would recognise the rest of it
		text, calls = withoutLastNumber(text), withoutLastNumber(calls)
	}
	return write(struct {
		Content   string `json:"content"`
		ToolCalls string `json:"tool_calls,omitzero"`
		IsCut     bool   `json:"is_cut,omitzero"`
	}{hide(text), hide(calls), said.isCut})
}

// withoutLastNumber cuts off the last word, and digits before it: "call 98765 43" becomes "call".
func withoutLastNumber(text string) string {
	if space := strings.LastIndexAny(text, " \n\""); space != -1 {
		text = text[:space]
	}
	return strings.TrimRight(text, "+-.() \n\"0123456789")
}

// beginningOf never leaves half a letter at the end.
func beginningOf(text string, length int) string {
	if len(text) <= length {
		return text
	}
	return strings.ToValidUTF8(text[:length], "")
}

func write(value any) jsontext.Value {
	// A caller can send letters that are not UTF-8. They must not cost us the whole trace.
	text, err := json.Marshal(value, jsontext.AllowInvalidUTF8(true))
	if err != nil {
		return jsontext.Value("{}")
	}
	return text
}
