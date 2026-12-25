package guardrails

import "strings"

// RestoreStream puts the personal data back into an answer while it arrives.
//
// A placeholder can be cut in two: "[PHO" and "NE_1]". So the end of a piece is held back while it could be the beginning
// of a placeholder. Everything else goes on at once.
func RestoreStream(stream Stream, hidden *Hidden) Stream {
	if hidden.IsEmpty() {
		return stream
	}
	return hold(stream, restorer{hidden})
}

type restorer struct{ hidden *Hidden }

func (restorer restorer) take(_ channel, text string) (ready, waits string, err error) {
	if start := strings.LastIndexByte(text, '['); start != -1 && restorer.hidden.couldBecomePlaceholder(text[start:]) {
		text, waits = text[:start], text[start:]
	}
	return restorer.hidden.Restore(text), waits, nil
}

// finish: the text is over, so it was no placeholder.
func (restorer restorer) finish(_ channel, text string) (string, error) { return text, nil }
