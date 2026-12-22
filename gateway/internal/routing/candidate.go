// Package routing decides which models can answer a request, and in what order they are asked.
//
// It only looks at values. Whether a model is resting or broken is the business of internal/resilience, at the moment
// the model is asked.
package routing

// Candidate is one model of a route, with everything a decision can depend on.
type Candidate struct {
	Model    string // our own name for it, such as "groq-large"
	Provider string // such as "groq"

	SupportsTools bool
	ContextWindow int // how many tokens question and answer may have together

	// Prices are for a million tokens, in micro-rupees: ₹1 is 1,000,000. Whole numbers cannot be rounded wrongly.
	InputPrice  int64
	OutputPrice int64

	// Quality is from 0 to 1. nil means that nobody has measured it.
	Quality *float64

	Position int // the order that the team chose. It decides whenever two models are equal
	Weight   int // the share of requests, for the strategy "weighted"
}

// Needs is what a request demands from a model.
type Needs struct {
	Tools        bool
	InputTokens  int // estimated
	OutputTokens int // the most that the caller allows, or a usual length
}

// Capable keeps the models that can serve the request at all.
func Capable(candidates []Candidate, needs Needs) []Candidate {
	var capable []Candidate
	for _, candidate := range candidates {
		if needs.Tools && !candidate.SupportsTools {
			continue
		}
		if needs.InputTokens+needs.OutputTokens > candidate.ContextWindow {
			continue
		}
		capable = append(capable, candidate)
	}
	return capable
}
