package chat

import "encoding/json/jsontext"

// Some callers speak Anthropic's format, and so do some providers. When both do, translating to our shapes and back would
// lose what only that format has: signatures of thoughts, marks for the provider's cache, tools that run at the provider.
// So the original travels beside our shapes. Our own steps look at our shapes, and the adapter sends the original.

// Original is a question as its caller wrote it.
type Original struct {
	Body    jsontext.Value    // the guardrails hide personal data here too
	Headers map[string]string // those that belong to the format, such as "Anthropic-Beta"
}

// OriginalEvent is one event of a streamed answer as the provider sent it.
type OriginalEvent struct {
	Type string
	Data jsontext.Value

	// Text is what this event adds to a text. The piece beside it says the same, unless a guardrail has changed it there.
	Text string

	// EndsText is true for the event that closes a text. Whoever holds back the end of a text must hand it out now.
	EndsText bool
}
