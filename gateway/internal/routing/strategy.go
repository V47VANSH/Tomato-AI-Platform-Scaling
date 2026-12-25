package routing

import (
	"cmp"
	"crypto/sha256"
	"encoding/binary"
	"math"
	"slices"
	"time"
)

// Strategy puts the models of a route in order. The first is asked first, and the others wait in case it fails.
type Strategy interface {
	Order(candidates []Candidate, situation Situation) []Candidate
}

// Situation is what a strategy may look at besides the models.
type Situation struct {
	Needs Needs

	// Session is the same for all requests of one conversation, so that it stays with one model. Requests without a
	// session bring a random text.
	Session string

	// FirstWord returns how fast a model has been lately. false means that we do not know.
	FirstWord func(model string) (time.Duration, bool)
}

// strategies are the names that a route can have in the database.
var strategies = map[string]Strategy{
	"cheapest":     cheapest{},
	"fastest":      fastest{},
	"best_quality": bestQuality{},
	"weighted":     weighted{},
	"in_order":     inOrder{},
}

// Find returns the strategy with this name, and false if there is none.
func Find(name string) (Strategy, bool) {
	strategy, exists := strategies[name]
	return strategy, exists
}

// An empty struct has no values. These types only carry their method.
type (
	cheapest    struct{}
	fastest     struct{}
	bestQuality struct{}
	weighted    struct{}
	inOrder     struct{}
)

// Order keeps the order that the team chose.
func (inOrder) Order(candidates []Candidate, _ Situation) []Candidate {
	return sortedBy(candidates, func(Candidate) float64 { return 0 })
}

// Order asks the model first that should cost least for this request. A cheap question can have an expensive answer, so
// both lengths count.
func (cheapest) Order(candidates []Candidate, situation Situation) []Candidate {
	return sortedBy(candidates, func(candidate Candidate) float64 {
		// Not divided by a million, because the order is the same without it.
		return float64(candidate.InputPrice)*float64(situation.Needs.InputTokens) +
			float64(candidate.OutputPrice)*float64(situation.Needs.OutputTokens)
	})
}

// tryShare is how many requests go first to a model whose speed we do not know: one in twenty.
const tryShare = 0.05

// Order asks the model first that lately needed least time for its first word.
//
// A model we know nothing about must get a request now and then, or we would never learn its speed. But only a few:
// if all went there until the first answer came, hundreds of callers at once could wait for a slow model.
func (fastest) Order(candidates []Candidate, situation Situation) []Candidate {
	return sortedBy(candidates, func(candidate Candidate) float64 {
		wait, isKnown := situation.FirstWord(candidate.Model)
		switch {
		case isKnown:
			return wait.Seconds()
		case draw(situation.Session, candidate.Model) <= tryShare:
			return 0 // this request tries it
		default:
			return math.Inf(1) // after all that we know
		}
	})
}

// Order asks the best model first. Those that nobody has measured come last.
func (bestQuality) Order(candidates []Candidate, _ Situation) []Candidate {
	return sortedBy(candidates, func(candidate Candidate) float64 {
		if candidate.Quality == nil {
			return 1 // worse than the lowest score, which becomes 0 here
		}
		return -*candidate.Quality
	})
}

// Order shares the requests by weight. With the weights 3 and 1, three of four sessions get the first model.
//
// The method is called weighted rendezvous hashing. Each model draws a number from the name of the session and its own
// name, so the same session always gives the same order, on every gateway and without anything to remember. If a model
// is added or removed, only the sessions that it wins or loses change.
func (weighted) Order(candidates []Candidate, situation Situation) []Candidate {
	return sortedBy(candidates, func(candidate Candidate) float64 {
		if candidate.Weight <= 0 {
			return math.Inf(1) // only if all others fail
		}
		// This formula turns an even draw into one where a model with twice the weight wins twice as often.
		return -math.Log(draw(situation.Session, candidate.Model)) / float64(candidate.Weight)
	})
}

// SlowLast moves the models to the end that are slow at the moment. Among each other they keep their order, and so do the
// others.
func SlowLast(candidates []Candidate, isSlow func(model string) bool) []Candidate {
	quick := keep(candidates, func(candidate Candidate) bool { return !isSlow(candidate.Model) })
	slow := keep(candidates, func(candidate Candidate) bool { return isSlow(candidate.Model) })
	return append(quick, slow...)
}

// First moves one model to the front, if it is there.
func First(candidates []Candidate, model string) []Candidate {
	chosen := keep(candidates, func(candidate Candidate) bool { return candidate.Model == model })
	others := keep(candidates, func(candidate Candidate) bool { return candidate.Model != model })
	return append(chosen, others...)
}

// draw returns a number above 0 and at most 1. It looks random but is always the same for the same two names.
func draw(session, model string) float64 {
	// The zero byte keeps "ab" + "c" apart from "a" + "bc".
	digest := sha256.Sum256([]byte(session + "\x00" + model))
	number := binary.BigEndian.Uint64(digest[:8]) >> 11 // 53 bits, which is what a float64 can hold exactly
	return 1 - float64(number)/(1<<53)
}

// sortedBy returns a new list with the lowest score first. Equal scores follow the team's own order.
func sortedBy(candidates []Candidate, score func(Candidate) float64) []Candidate {
	type scored struct {
		candidate Candidate
		score     float64
	}
	list := make([]scored, 0, len(candidates))
	for _, candidate := range candidates {
		list = append(list, scored{candidate, score(candidate)})
	}
	slices.SortFunc(list, func(a, b scored) int {
		return cmp.Or(cmp.Compare(a.score, b.score), cmp.Compare(a.candidate.Position, b.candidate.Position))
	})

	sorted := make([]Candidate, 0, len(list))
	for _, entry := range list {
		sorted = append(sorted, entry.candidate)
	}
	return sorted
}
