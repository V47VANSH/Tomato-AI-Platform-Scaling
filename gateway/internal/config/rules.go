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

// The subjects. The first two belong to the key, so nobody can claim them. A label is only what the caller says.
const (
	AboutApplication Subject = "application"
	AboutEnvironment Subject = "environment"
	AboutLabel       Subject = "label"
)

// Suit says whether the model may be asked for this caller and these labels.
func (rules Rules) Suit(key *Key, labels map[string]string) bool {
	for _, condition := range rules.OnlyFor {
		var value string
		switch condition.About {
		case AboutApplication:
			value = key.Application
		case AboutEnvironment:
			value = key.Environment
		case AboutLabel:
			value = labels[condition.Label]
		}
		if !slices.Contains(condition.Values, value) {
			return false
		}
	}
	return true
}

// readRules refuses what we do not understand. Leaving out a condition would send a request where it must not go.
func (work *preparation) readRules(route RouteDocument, target TargetDocument) Rules {
	document := target.Rules
	if document == nil {
		return Rules{}
	}
	rules := Rules{
		Tries: document.Tries, Pause: milliseconds(document.PauseMs), FirstWord: milliseconds(document.FirstWordMs),
		GoOnAfter: document.GoOnAfter, IsNeverStandIn: document.IsNeverStandIn, Settings: document.Settings, Headers: document.Headers,
	}
	for _, condition := range document.OnlyFor {
		about := Subject(condition.About)
		if about != AboutApplication && about != AboutEnvironment && about != AboutLabel {
			work.refuse("route %s has a condition about the unknown %q", route.Name, condition.About)
		}
		rules.OnlyFor = append(rules.OnlyFor, Condition{About: about, Label: condition.Label, Values: condition.Values})
	}
	return rules
}

func milliseconds(count int) time.Duration {
	return time.Duration(count) * time.Millisecond
}
