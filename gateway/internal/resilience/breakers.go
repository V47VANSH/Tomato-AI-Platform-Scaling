package resilience

import (
	"sync"
	"time"
)

// forgetAfter is longer than the longest wait, so an open breaker is never forgotten.
const forgetAfter = 2 * longestWait

// Breakers holds one breaker for each name. A name is a model, or a key and a model for failures by the chaos header:
// those must never keep other teams from a model (docs/decisions/0008).
type Breakers struct {
	lock        sync.Mutex
	byName      map[string]*namedBreaker
	lastCleanup time.Time
}

type namedBreaker struct {
	breaker  *Breaker
	lastUsed time.Time
}

// NewBreakers returns an empty set.
func NewBreakers() *Breakers {
	return &Breakers{byName: map[string]*namedBreaker{}}
}

// Get returns the breaker with this name, and makes a new one if there is none.
func (breakers *Breakers) Get(name string, now time.Time) *Breaker {
	breakers.lock.Lock()
	defer breakers.lock.Unlock()

	breakers.cleanUp(now)
	named := breakers.byName[name]
	if named == nil {
		named = &namedBreaker{breaker: NewBreaker()}
		breakers.byName[name] = named
	}
	named.lastUsed = now
	return named.breaker
}

// cleanUp forgets breakers that nobody used for a while. Otherwise every test key would stay in memory for ever.
func (breakers *Breakers) cleanUp(now time.Time) {
	if now.Sub(breakers.lastCleanup) < forgetAfter {
		return
	}
	breakers.lastCleanup = now
	for name, named := range breakers.byName {
		if now.Sub(named.lastUsed) >= forgetAfter {
			delete(breakers.byName, name)
		}
	}
}
