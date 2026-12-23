package config

import (
	"bytes"
	"context"
	"errors"
	"log/slog"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

func TestOnlyARealProblemIsLogged(t *testing.T) {
	for _, testCase := range []struct {
		name     string
		problem  error
		hasLeft  bool
		expected bool
	}{
		{"it works", nil, false, false},
		{"it does not work", errors.New("no connection"), false, true},
		{"we are stopping", errors.New("no connection"), true, false},
	} {
		synctest.Test(t, func(t *testing.T) {
			before := slog.Default()
			log := &bytes.Buffer{}
			slog.SetDefault(slog.New(slog.NewJSONHandler(log, nil)))
			defer slog.SetDefault(before)

			store, source := newExampleStore(t)
			source.err, source.delay = testCase.problem, time.Second
			ctx, stop := context.WithTimeout(t.Context(), 1500*time.Millisecond)
			if testCase.hasLeft {
				stop()
			}
			store.KeepCurrent(ctx, nil)
			stop()
			time.Sleep(longestFetch) // the last question ends by itself
			if isLogged := strings.Contains(log.String(), "could not be fetched"); isLogged != testCase.expected {
				t.Errorf("%s: %s", testCase.name, log)
			}
		})
	}
}

func TestSettingsAreAskedForAgainAndAgain(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store, source := newExampleStore(t)
		source.err = errors.New("no connection")
		ctx, stop := context.WithCancel(t.Context())
		changed := make(chan struct{})
		done := make(chan struct{})
		go func() {
			defer close(done)
			store.KeepCurrent(ctx, changed)
		}()
		expect := func(when string, questions int) {
			t.Helper()
			synctest.Wait()
			if source.questions() != questions {
				t.Errorf("%s: %d questions, expected %d", when, source.questions(), questions)
			}
		}

		expect("at the start", 1)
		time.Sleep(time.Second)
		expect("without settings, after a second", 2)
		source.change(func() { source.err = nil })
		time.Sleep(time.Second)
		expect("after another second", 3)

		time.Sleep(10*time.Second - time.Nanosecond)
		expect("with settings, just before ten seconds", 3)
		time.Sleep(time.Nanosecond)
		expect("after ten seconds", 4)
		changed <- struct{}{}
		expect("after a message", 5)
		stop()
		<-done
	})
}
