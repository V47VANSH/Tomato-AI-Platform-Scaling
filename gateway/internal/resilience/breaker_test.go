package resilience

import (
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

var start = time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)

// at is a moment, counted from the start of the test.
func at(sinceStart time.Duration) time.Time { return start.Add(sinceStart) }

// attempt lets one request pass and end at the same moment.
func attempt(t *testing.T, breaker *Breaker, now time.Time, outcome Outcome) (opened bool) {
	t.Helper()
	visit := breaker.Enter(now)
	if visit == nil {
		t.Fatalf("nobody may pass at %s", now.Sub(start))
	}
	return visit.Finish(now, outcome)
}

func expectPass(t *testing.T, breaker *Breaker, now time.Time, expected bool) {
	t.Helper()
	visit := breaker.Enter(now)
	if (visit != nil) != expected {
		t.Fatalf("at %s: may pass is %t, expected %t", now.Sub(start), visit != nil, expected)
	}
	if visit != nil {
		visit.Finish(now, Unknown)
	}
}

// openAt breaks a new breaker by five failures in a row.
func openAt(t *testing.T, now time.Time) *Breaker {
	t.Helper()
	breaker := NewBreaker()
	for number := 1; number <= 5; number++ {
		if opened := attempt(t, breaker, now, Failed); opened != (number == 5) {
			t.Fatalf("after failure %d: opened is %t", number, opened)
		}
	}
	return breaker
}

func TestFiveFailuresInARowOpenIt(t *testing.T) {
	expectPass(t, openAt(t, at(0)), at(0), false)
}

func TestASuccessBreaksTheRow(t *testing.T) {
	breaker := NewBreaker()
	for _, outcome := range []Outcome{Failed, Failed, Failed, Failed, Worked, Failed, Failed, Failed, Failed} {
		if attempt(t, breaker, at(0), outcome) {
			t.Fatal("it opened")
		}
	}
	// An unknown outcome is no success, so this is the fifth failure in a row.
	attempt(t, breaker, at(0), Unknown)
	if !attempt(t, breaker, at(0), Failed) {
		t.Error("it did not open")
	}
}

// play makes one attempt for each letter of a pattern such as "xxoo": x failed, o worked.
func play(t *testing.T, breaker *Breaker, now time.Time, pattern string) (opened bool) {
	t.Helper()
	for _, letter := range pattern {
		outcome := Worked
		if letter == 'x' {
			outcome = Failed
		}
		opened = attempt(t, breaker, now, outcome)
	}
	return opened
}

func TestHalfOfTheLastTwentyCallsOpenIt(t *testing.T) {
	cases := []struct {
		name, early, late string
		lateAt            time.Duration
		opens             bool
	}{
		{"10 of 20 failed", "ooxxooxxooxxooxxoox", "x", 0, true},
		{"9 of 20 failed", "ooxxooxxooxxoooxoox", "x", 0, false},
		{"10 of 19 failed", "oxxooxxooxxooxxoox", "x", 0, false},
		{"the oldest of 21 no longer counts", "xooxxooxxooxxoooxoox", "x", 0, false},
		{"all within 30 s", "ooxxooxxooxxooxxoox", "x", 30 * time.Second, true},
		{"the first ones are older", "ooxxooxxooxxooxxoox", "x", 30*time.Second + 1, false},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			breaker := NewBreaker()
			if play(t, breaker, at(0), testCase.early) {
				t.Fatal("it opened too early")
			}
			if opened := play(t, breaker, at(testCase.lateAt), testCase.late); opened != testCase.opens {
				t.Errorf("opened is %t, expected %t", opened, testCase.opens)
			}
		})
	}
}

func TestThreeSuccessfulTrialsCloseIt(t *testing.T) {
	breaker := openAt(t, at(0))
	expectPass(t, breaker, at(30*time.Second-1), false)

	attempt(t, breaker, at(30*time.Second), Worked)
	attempt(t, breaker, at(30*time.Second), Worked)
	attempt(t, breaker, at(30*time.Second), Unknown) // says nothing, so one trial is still missing
	attempt(t, breaker, at(30*time.Second), Worked)

	// Closed again: many may pass at once, and the old failures are forgotten.
	for range 10 {
		if breaker.Enter(at(31*time.Second)) == nil {
			t.Fatal("it is not closed")
		}
	}
	if play(t, breaker, at(31*time.Second), "xxxx") {
		t.Error("it remembers old failures")
	}
	if !play(t, breaker, at(31*time.Second), "x") {
		t.Error("it no longer opens")
	}
	expectPass(t, breaker, at(61*time.Second-1), false) // and the wait is the short one again
	expectPass(t, breaker, at(61*time.Second), true)
}

func TestOnlyThreeTrialsAtOnce(t *testing.T) {
	breaker, now := openAt(t, at(0)), at(30*time.Second)
	first, second, third := breaker.Enter(now), breaker.Enter(now), breaker.Enter(now)
	if first == nil || second == nil || third == nil {
		t.Fatal("fewer than three trials may pass")
	}
	expectPass(t, breaker, now, false)

	first.Finish(now, Worked)
	expectPass(t, breaker, now, false) // one worked and two are running, which can be enough
	second.Finish(now, Unknown)
	expectPass(t, breaker, now, true) // that one was lost, so another may take its place
	if third.Finish(now, Failed) != true {
		t.Error("a failed trial did not open it")
	}
	expectPass(t, breaker, now, false)
}

func TestTheWaitDoublesUpToFiveMinutes(t *testing.T) {
	breaker, now := openAt(t, at(0)), at(0)
	for _, seconds := range []time.Duration{30, 60, 120, 240, 300, 300} {
		wait := seconds * time.Second
		if available := breaker.AvailableAt(); !available.Equal(now.Add(wait)) {
			t.Fatalf("it opens again after %s, expected %s", available.Sub(now), wait)
		}
		expectPass(t, breaker, now.Add(wait-1), false)
		now = now.Add(wait)
		if !attempt(t, breaker, now, Failed) {
			t.Fatal("a failed trial did not open it")
		}
	}
}

// An answer can take a minute. When it ends, the breaker may be in another round, and the news is old.
func TestLateResultsAreIgnored(t *testing.T) {
	breaker := NewBreaker()
	late := breaker.Enter(at(0))
	play(t, breaker, at(0), "xxxxx")

	now := at(30 * time.Second)
	breaker.Enter(now).Finish(now, Worked) // on trial now
	if late.Finish(now, Failed) {
		t.Error("an old failure ended the trial")
	}
	attempt(t, breaker, now, Worked)
	attempt(t, breaker, now, Worked)
	expectPass(t, breaker, now, true)
}

func TestRest(t *testing.T) {
	cases := map[time.Duration]time.Duration{ // advice of the provider -> how long it really rests
		0:               10 * time.Second,
		time.Second:     time.Second,
		5 * time.Minute: 5 * time.Minute,
		24 * time.Hour:  5 * time.Minute,
	}
	for advice, rest := range cases {
		breaker := NewBreaker()
		breaker.Rest(at(0), advice)
		expectPass(t, breaker, at(rest-1), false)
		expectPass(t, breaker, at(rest), true)
		if !breaker.AvailableAt().Equal(at(rest)) {
			t.Errorf("advice %s: available at %s", advice, breaker.AvailableAt().Sub(start))
		}
	}
}

func TestTheLaterOfRestAndWaitCounts(t *testing.T) {
	breaker := openAt(t, at(0)) // until 30 s
	breaker.Rest(at(0), 20*time.Second)
	if available := breaker.AvailableAt(); !available.Equal(at(30 * time.Second)) {
		t.Errorf("available at %s, expected 30s", available.Sub(start))
	}
	breaker.Rest(at(0), 40*time.Second)
	if available := breaker.AvailableAt(); !available.Equal(at(40 * time.Second)) {
		t.Errorf("available at %s, expected 40s", available.Sub(start))
	}
	expectPass(t, breaker, at(35*time.Second), false)
}

func TestManyCallersAtOnce(t *testing.T) {
	breaker := openAt(t, at(0))
	var passed, openings atomic.Int32
	var everybody sync.WaitGroup
	for range 100 {
		everybody.Go(func() {
			if visit := breaker.Enter(at(time.Minute)); visit != nil {
				passed.Add(1)
				if visit.Finish(at(time.Minute), Failed) {
					openings.Add(1)
				}
			}
		})
	}
	everybody.Wait()
	if passed.Load() < 1 || passed.Load() > 3 || openings.Load() != 1 {
		t.Errorf("%d passed and it opened %d times", passed.Load(), openings.Load())
	}
}

func TestAnotherGatewayOpensIt(t *testing.T) {
	breaker := NewBreaker()
	breaker.OpenFor(at(0), time.Minute)
	expectPass(t, breaker, at(time.Minute-1), false)
	if breaker.AvailableAt() != at(time.Minute) {
		t.Errorf("available at %s", breaker.AvailableAt())
	}

	// From here on it goes as always: a failed trial doubles the wait.
	attempt(t, breaker, at(time.Minute), Failed)
	expectPass(t, breaker, at(3*time.Minute-1), false)
	expectPass(t, breaker, at(3*time.Minute), true)
}

func TestTheLongerPeriodCountsWhenBothKnow(t *testing.T) {
	breaker := openAt(t, at(0))
	breaker.OpenFor(at(0), 10*time.Second)
	if breaker.AvailableAt() != at(30*time.Second) {
		t.Errorf("a shorter one was taken: %s", breaker.AvailableAt())
	}
	breaker.OpenFor(at(20*time.Second), time.Minute)
	if breaker.AvailableAt() != at(80*time.Second) {
		t.Errorf("a longer one was not taken: %s", breaker.AvailableAt())
	}
}

func TestNobodyCanCloseAModelForLong(t *testing.T) {
	breaker := NewBreaker()
	breaker.OpenFor(at(0), 24*time.Hour)
	if breaker.AvailableAt() != at(5*time.Minute) {
		t.Errorf("available at %s", breaker.AvailableAt())
	}
}

func TestAVisitFromBeforeTheMessageSaysNothing(t *testing.T) {
	breaker := NewBreaker()
	visit := breaker.Enter(at(0))
	breaker.OpenFor(at(0), time.Minute)
	if visit.Finish(at(1), Failed) || breaker.AvailableAt() != at(time.Minute) {
		t.Error("it changed the breaker")
	}
}

func TestTheStateInOneWord(t *testing.T) {
	expect := func(breaker *Breaker, now time.Time, expected string) {
		t.Helper()
		if state := breaker.State(now); state != expected {
			t.Errorf("at %s: %s, expected %s", now.Sub(start), state, expected)
		}
	}
	breaker := NewBreaker()
	expect(breaker, at(0), "closed")
	breaker.Rest(at(0), 5*time.Second)
	expect(breaker, at(5*time.Second-1), "open")
	expect(breaker, at(5*time.Second), "closed")

	breaker = openAt(t, at(0))
	expect(breaker, at(firstWait-1), "open")
	expect(breaker, at(firstWait), "half_open")
	attempt(t, breaker, at(firstWait), Worked)
	expect(breaker, at(firstWait), "half_open")
}
