package resilience

import (
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/providers"
)

func TestTheReactionToEachFailure(t *testing.T) {
	cases := []struct {
		kind          providers.FailureKind
		first, second NextStep
		outcome       Outcome
	}{
		{providers.Unreachable, SameModelAgain, NextModel, Failed},
		{providers.ServerError, SameModelAgain, NextModel, Failed},
		{providers.BrokenAnswer, SameModelAgain, NextModel, Failed},
		{providers.TooSlow, NextModel, NextModel, Failed},
		{providers.TimedOut, NextModel, NextModel, Failed},
		{providers.OurMistake, NextModel, NextModel, Failed},
		{providers.RateLimited, NextModel, NextModel, Unknown},
		{providers.CallersMistake, GiveUp, GiveUp, Worked},
		{providers.Chaos, NextModel, NextModel, Failed},
		{providers.CallerLeft, GiveUp, GiveUp, Unknown},
	}
	for _, testCase := range cases {
		if got, expected := ReactTo(testCase.kind, false), (Reaction{testCase.first, testCase.outcome}); got != expected {
			t.Errorf("%s, first attempt: %+v, expected %+v", testCase.kind, got, expected)
		}
		if got, expected := ReactTo(testCase.kind, true), (Reaction{testCase.second, testCase.outcome}); got != expected {
			t.Errorf("%s, second attempt: %+v, expected %+v", testCase.kind, got, expected)
		}
	}
	if len(cases) != len(reactions) {
		t.Errorf("%d kinds are tested, but %d exist", len(cases), len(reactions))
	}
}

func TestThePauseBeforeARetry(t *testing.T) {
	cases := map[float64]time.Duration{0: 100 * time.Millisecond, 0.5: 200 * time.Millisecond, 1: 300 * time.Millisecond}
	for random, expected := range cases {
		if got := PauseBeforeRetry(random); got != expected {
			t.Errorf("for %v it is %s, expected %s", random, got, expected)
		}
	}
}
