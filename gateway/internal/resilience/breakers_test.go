package resilience

import (
	"testing"
	"time"
)

func TestEachNameHasItsOwnBreaker(t *testing.T) {
	breakers := NewBreakers()
	play(t, breakers.Get("groq-large", at(0)), at(0), "xxxxx")
	expectPass(t, breakers.Get("groq-large", at(0)), at(0), false)
	expectPass(t, breakers.Get("groq-small", at(0)), at(0), true)
}

func TestForgottenAfterTenMinutesWithoutUse(t *testing.T) {
	breakers := NewBreakers()
	unused, used := breakers.Get("unused", at(0)), breakers.Get("used", at(0))

	breakers.Get("used", at(time.Second))
	breakers.Get("other", at(10*time.Minute-1)) // too early to clean up
	if len(breakers.byName) != 3 {
		t.Errorf("%d are left just before the time", len(breakers.byName))
	}
	breakers.Get("other", at(10*time.Minute))
	if len(breakers.byName) != 2 {
		t.Errorf("%d are left at the time", len(breakers.byName))
	}
	if breakers.Get("used", at(10*time.Minute)) != used {
		t.Error("one that was used is gone")
	}
	if breakers.Get("unused", at(10*time.Minute)) == unused {
		t.Error("one that was not used is still there")
	}
}
