package mockprovider

import (
	"context"
	"testing"
	"testing/synctest"
	"time"
)

func TestWaitingStopsWhenTheCallerLeaves(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		// This caller leaves after one second.
		ctx, stop := context.WithTimeout(t.Context(), time.Second)
		defer stop() // "defer" runs when the function ends, like "finally"

		start := time.Now()
		reachedTheMoment := waitUntil(ctx, start.Add(time.Hour))

		if reachedTheMoment {
			t.Error("the wait was not stopped")
		}
		if waited := time.Since(start); waited != time.Second {
			t.Errorf("waited %s, expected 1s", waited)
		}
	})
}
