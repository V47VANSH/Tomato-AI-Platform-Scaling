// Package routing decides which models can answer a request, and in what order they are asked.
//
// It only looks at values. Whether a model is resting or broken is the business of internal/resilience, at the moment
// the model is asked.
package routing

// Candidate is one model of a route, with everything a decision can depend on.
type Candidate struct {
	Model    string // our own name for it, such as "groq-large"
	Provider string // such as "groq"

	SupportsTools      bool
	SupportsJSONSchema bool
	ContextWindow      int // how many tokens question and answer may have together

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
	JSONSchema   bool // the answer has to follow a schema
	InputTokens  int  // estimated
	OutputTokens int  // the most that the caller allows, or a usual length
}

// Capable keeps the models that can serve the request.
//
// Only tools are a must: a model without them would ignore half of the question. The rest is a preference. The length is
// our own estimate, and an estimate must not refuse a request that a provider might accept.
func Capable(candidates []Candidate, needs Needs) []Candidate {
	capable := keep(candidates, func(candidate Candidate) bool {
		return candidate.SupportsTools || !needs.Tools
	})
	capable = prefer(capable, func(candidate Candidate) bool {
		return needs.InputTokens+needs.OutputTokens <= candidate.ContextWindow
	})
	return prefer(capable, func(candidate Candidate) bool {
		return candidate.SupportsJSONSchema || !needs.JSONSchema
	})
}

// keep returns the models for which the rule says yes. A function can be a value in Go, as in Python.
func keep(candidates []Candidate, rule func(Candidate) bool) []Candidate {
	var kept []Candidate
	for _, candidate := range candidates {
		if rule(candidate) {
			kept = append(kept, candidate)
		}
	}
	return kept
}

// prefer is the same, but if the rule leaves nobody, it does not count.
func prefer(candidates []Candidate, rule func(Candidate) bool) []Candidate {
	if kept := keep(candidates, rule); len(kept) > 0 {
		return kept
	}
	return candidates
}
