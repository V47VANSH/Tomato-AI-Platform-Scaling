package routing

import (
	"sync"
	"time"
)

const (
	// newestShare is how much the newest measurement counts. With 0.2, about the last ten matter.
	newestShare = 0.2

	// speedIsOldAfter lets a slow model try again. It gets no requests while others are faster, so without this it would
	// be called slow for ever because of one bad minute.
	speedIsOldAfter = 5 * time.Minute
)

// Speeds remembers how long each model lately took to its first word.
type Speeds struct {
	lock    sync.Mutex
	byModel map[string]speed
}

type speed struct {
	average    time.Duration
	measuredAt time.Time
}

// NewSpeeds returns an empty memory.
func NewSpeeds() *Speeds {
	return &Speeds{byModel: map[string]speed{}}
}

// Add notes one measurement. Only streamed answers have a first word that can be measured.
func (speeds *Speeds) Add(model string, now time.Time, firstWord time.Duration) {
	speeds.lock.Lock()
	defer speeds.lock.Unlock()

	average := firstWord
	if known, exists := speeds.byModel[model]; exists && !known.isOld(now) {
		change := float64(firstWord-known.average) * newestShare
		average = known.average + time.Duration(change)
	}
	speeds.byModel[model] = speed{average: average, measuredAt: now}
}

// FirstWord returns the average, and false if we know nothing recent.
func (speeds *Speeds) FirstWord(model string, now time.Time) (time.Duration, bool) {
	speeds.lock.Lock()
	defer speeds.lock.Unlock()

	known, exists := speeds.byModel[model]
	if !exists || known.isOld(now) {
		return 0, false
	}
	return known.average, true
}

func (known speed) isOld(now time.Time) bool {
	return now.Sub(known.measuredAt) > speedIsOldAfter
}
