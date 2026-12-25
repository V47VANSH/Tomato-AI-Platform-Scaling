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
		failure := &providers.Failure{Kind: testCase.kind, Status: 400}
		first, second := Patience{}.NextAfter(failure, 1), Patience{}.NextAfter(failure, 2)
		if first != testCase.first || second != testCase.second || OutcomeOf(testCase.kind) != testCase.outcome {
			t.Errorf("%s: %s, then %s, and the breaker learns %v", testCase.kind, first, second, OutcomeOf(testCase.kind))
		}
	}
	if len(cases) != len(reactions) {
		t.Errorf("%d kinds are tested, but %d exist", len(cases), len(reactions))
	}
}

func TestWhatARouteCanChange(t *testing.T) {
	broken, refused := &providers.Failure{Kind: providers.ServerError, Status: 500}, &providers.Failure{Kind: providers.CallersMistake, Status: 400}
	for _, testCase := range []struct {
		patience Patience
		failure  *providers.Failure
		tries    int
		expected NextStep
	}{
		{Patience{Tries: 1}, broken, 1, NextModel},
		{Patience{Tries: 3}, broken, 2, SameModelAgain},
		{Patience{Tries: 3}, broken, 3, NextModel},
		{Patience{GoOnAfter: []int{400}}, refused, 1, NextModel},
		{Patience{GoOnAfter: []int{422}}, refused, 1, GiveUp},
		{Patience{Tries: 3}, refused, 1, GiveUp}, // asking again would not help
	} {
		if got := testCase.patience.NextAfter(testCase.failure, testCase.tries); got != testCase.expected {
			t.Errorf("%+v after %d tries: %s, expected %s", testCase.patience, testCase.tries, got, testCase.expected)
		}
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
