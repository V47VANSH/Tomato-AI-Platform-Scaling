package config

import (
	"slices"
	"time"
)

// Rules are what a route says about one of its models. Without rules all of it is empty, and an empty field always means
// "as usual".
type Rules struct {
	Tries          int           // how often the model is asked before the next one
	Pause          time.Duration // between two tries
	FirstWord      time.Duration // how long it may take to its first word
	GoOnAfter      []int         // ask the next model also after these statuses, which usually end a request
	IsNeverStandIn bool          // it is only asked if it is the first choice

	Settings ModelSettings
	Headers  map[string]string // sent along to the provider
	OnlyFor  []Condition       // all of them must hold, or the model is left out
}

// Condition is one demand on a request.
type Condition struct {
	About  Subject
	Label  string   // which one, if it is about a label
	Values []string // any of them is right
}

// Subject is what a condition looks at.
type Subject string

// The subjects. A label is only what the caller says. Nobody can claim the others.
const (
	AboutApplication Subject = "application"
	AboutEnvironment Subject = "environment"
	AboutLabel       Subject = "label"

	// These are not for the models of a route, only for policies.
	AboutPerson Subject = "person" // who the key belongs to, by id
	AboutModel  Subject = "model"
	AboutRoute  Subject = "route"

	AboutProvider Subject = "provider" // only for limits
)

var subjectsOfRoutes = []Subject{AboutApplication, AboutEnvironment, AboutLabel}

// Suit says whether the model may be asked for this caller and these labels.
func (rules Rules) Suit(key *Key, labels map[string]string) bool {
	for _, condition := range rules.OnlyFor {
		if !condition.holds(Situation{Key: key, Labels: labels}) {
			return false
		}
	}
	return true
}

func (work *preparation) readRules(route RouteDocument, target TargetDocument) Rules {
	document := target.Rules
	if document == nil {
		return Rules{}
	}
	return Rules{
		Tries: document.Tries, Pause: milliseconds(document.PauseMs), FirstWord: milliseconds(document.FirstWordMs),
		GoOnAfter: document.GoOnAfter, IsNeverStandIn: document.IsNeverStandIn, Settings: document.Settings, Headers: document.Headers,
		OnlyFor: work.readConditions("route "+route.Name, document.OnlyFor, subjectsOfRoutes),
	}
}

// readConditions refuses what we do not understand. Leaving out a condition would send a request where it must not go.
func (work *preparation) readConditions(whose string, documents []ConditionDocument, known []Subject) []Condition {
	var conditions []Condition
	for _, document := range documents {
		about := Subject(document.About)
		if !slices.Contains(known, about) {
			work.refuse("%s has a condition about the unknown %q", whose, document.About)
		}
		conditions = append(conditions, Condition{About: about, Label: document.Label, Values: document.Values})
	}
	return conditions
}

func milliseconds(count int) time.Duration {
	return time.Duration(count) * time.Millisecond
}
