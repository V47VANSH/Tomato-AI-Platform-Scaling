package mockprovider

import (
	"context"
	"time"
)

// dueTime returns when the word with this number should leave. The first word has number 0.
//
// Every word is timed from the moment the request arrived, not from the word before it. Otherwise many tiny delays
// would add up, and a load test could no longer know how long the provider took.
func (settings Settings) dueTime(receivedAt time.Time, wordNumber int) time.Time {
	return receivedAt.Add(settings.FirstWordDelay + time.Duration(wordNumber)*settings.WordDelay)
}

// waitUntil waits for a moment. It returns false at once if the caller goes away first.
//
// A context tells a function when its work is no longer wanted. Each request has one, and it ends when the caller
// hangs up. "select" waits for several things and continues with whichever happens first.
func waitUntil(ctx context.Context, moment time.Time) bool {
	select {
	case <-time.After(time.Until(moment)):
		return true
	case <-ctx.Done():
		return false
	}
}
