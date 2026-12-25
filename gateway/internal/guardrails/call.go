package guardrails

import (
	"encoding/json/jsontext"
	"net/url"
	"strings"
	"unicode/utf8"

	"tomato-ai-platform/gateway/internal/chat"
)

// HideInCall returns a call to a web service without its personal data, for the trace, and what was found. The service itself
// gets the original: we do not know its format, and a placeholder in place of a phone number would break what it does.
//
// isReadable is false for a picture, a compressed file and everything else that is no text. Nobody has looked into it then.
func HideInCall(call chat.Call) (clean chat.Call, hidden *Hidden, isReadable bool) {
	hidden = newHidden()
	isReadable = isText(call.Body)
	learn := func(text string) string {
		hidden.learn(text)
		return text
	}
	changeCall(call, isReadable, learn) // once to learn all values, once to replace them everywhere
	return changeCall(call, isReadable, hidden.hide), hidden, isReadable
}

func isText(body []byte) bool {
	return utf8.Valid(body) && !strings.ContainsRune(string(body), 0)
}

// changeCall calls change for every text, in the form in which a person would read it.
func changeCall(call chat.Call, isReadable bool, change func(string) string) chat.Call {
	call.Rest = change(readable(call.Rest, url.PathUnescape))
	call.Query = change(readable(call.Query, url.QueryUnescape))
	switch {
	case !isReadable:
		call.Body = nil
	case jsontext.Value(call.Body).IsValid():
		work := changer{change: change}
		call.Body = work.changeJSON(call.Body, inText)
	case strings.HasPrefix(call.ContentType, "application/x-www-form-urlencoded"):
		call.Body = []byte(change(readable(string(call.Body), url.QueryUnescape)))
	default:
		call.Body = []byte(change(string(call.Body)))
	}
	return call
}

// readable turns "%2B91" into "+91". What cannot be read that way stays as it is.
func readable(text string, unescape func(string) (string, error)) string {
	if plain, err := unescape(text); err == nil {
		return plain
	}
	return text
}
