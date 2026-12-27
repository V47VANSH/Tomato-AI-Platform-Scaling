package config

import (
	"fmt"
	"slices"

	"tomato-ai-platform/gateway/internal/guardrails"
)

// Policy says when a group of checks runs. Several can apply to one request, and then all of them must be content
// (docs/decisions/0050).
type Policy struct {
	ID          string
	Name        string
	IsCompanys  bool   // the Platform team made it, for other teams too
	Message     string // what a refused caller reads. Empty: ours
	OnlyWatches bool   // it writes down what it found, and changes nothing

	places  map[guardrails.Place]bool
	onlyFor []Condition // all of them must hold
	except  []Condition // if one of them holds, the policy does not apply
	Checks  []PolicyCheck
}

// PolicyCheck is one check, and what happens when it finds something.
type PolicyCheck struct {
	*guardrails.Check
	WhenFound      Action
	PassesIfFailed bool     // when the check itself cannot work. Otherwise the request is refused
	Labels         []string // for the kind Labels: those that a request must have

	Model      *Model   // whom to ask, for the kinds Harmful and Web
	Categories []string // of a moderation model. None: whatever it finds harmful

	// IsBroken: somebody wrote a pattern that Go cannot read, or the model to ask is switched off. Only this check fails then,
	// and not the settings of the whole company.
	IsBroken bool
}

// Action is what a policy does about something that it found.
type Action string

// The actions.
const (
	Refuse Action = "refuse"
	Hide   Action = "hide" // a sign stands in its place
	Note   Action = "note" // write it down, and nothing more
)

// canHide says for which checks a part of the text can be taken out. The others are about the text as a whole, and for them
// hiding means refusing.
var canHide = map[guardrails.CheckKind]bool{
	guardrails.PersonalData: true, guardrails.Secrets: true, guardrails.Words: true, guardrails.Links: true,
}

// Situation is what the conditions of a policy look at.
type Situation struct {
	Key    *Key
	Labels map[string]string
	Route  string
	Models []string // that may be asked, or the one that answered

	Provider string // the account of the one model that is asked now. Only limits look at it
}

// AppliesTo says whether the policy is meant for a request.
func (policy *Policy) AppliesTo(situation Situation) bool {
	return suits(situation, policy.onlyFor, policy.except)
}

// suits says whether all of the first conditions hold, and none of the second.
func suits(situation Situation, onlyFor, except []Condition) bool {
	for _, condition := range onlyFor {
		if !condition.holds(situation) {
			return false
		}
	}
	return !slices.ContainsFunc(except, func(condition Condition) bool { return condition.holds(situation) })
}

// AsksOutside says whether the policy has a check that somebody else does.
func (policy *Policy) AsksOutside() bool {
	return slices.ContainsFunc(policy.Checks, PolicyCheck.AsksOutside)
}

// AsksOutside says whether a model or a web service does this check.
func (check PolicyCheck) AsksOutside() bool {
	return check.Kind == guardrails.Harmful || check.Kind == guardrails.Web
}

// LooksAt says whether the policy looks at this place.
func (policy *Policy) LooksAt(place guardrails.Place) bool {
	return policy.places[place]
}

func (condition Condition) holds(situation Situation) bool {
	var value string
	switch condition.About {
	case AboutApplication:
		value = situation.Key.Application
	case AboutEnvironment:
		value = situation.Key.Environment
	case AboutLabel:
		value = situation.Labels[condition.Label]
	case AboutPerson:
		value = situation.Key.Person()
	case AboutRoute:
		value = situation.Route
	case AboutProvider:
		value = situation.Provider
	case AboutModel:
		return slices.ContainsFunc(situation.Models, func(model string) bool { return slices.Contains(condition.Values, model) })
	}
	return slices.Contains(condition.Values, value)
}

var placesOfPolicies = []guardrails.Place{
	guardrails.InQuestion, guardrails.InAnswer, guardrails.BeforeTool, guardrails.AfterTool, guardrails.InPassage,
}

var subjectsOfPolicies = []Subject{AboutApplication, AboutEnvironment, AboutLabel, AboutPerson, AboutRoute, AboutModel}

// addPolicies gives each team the policies that count for it: first those of the company, then its own.
func (work *preparation) addPolicies(groups []GuardrailGroupDocument, policies []PolicyDocument) {
	checks := map[string][]PolicyCheck{}
	for _, group := range groups {
		checks[group.ID] = []PolicyCheck{}
		for _, document := range group.Checks {
			checks[group.ID] = append(checks[group.ID], work.readCheck(group, document))
		}
	}
	for _, document := range policies {
		policy := work.readPolicy(document)
		if policy.Checks = checks[document.GroupID]; policy.Checks == nil {
			work.refuse("policy %s uses the unknown group %s", document.Name, document.GroupID)
		}
		work.forTeams("policy "+document.Name, document.IsForAll, document.TeamIDs, func(team *Team) { team.addPolicy(policy) })
	}
}

func (team *Team) addPolicy(policy *Policy) {
	if policy.IsCompanys {
		team.Policies = append([]*Policy{policy}, team.Policies...)
		return
	}
	team.Policies = append(team.Policies, policy)
}

func (work *preparation) readPolicy(document PolicyDocument) *Policy {
	policy := &Policy{
		ID: document.ID, Name: document.Name, IsCompanys: document.IsCompanys, Message: document.Message, OnlyWatches: document.OnlyWatches,
		places: map[guardrails.Place]bool{},
	}
	for _, name := range document.Places {
		place := guardrails.Place(name)
		if !slices.Contains(placesOfPolicies, place) {
			work.refuse("policy %s looks at the unknown place %q", document.Name, name)
		}
		policy.places[place] = true
	}
	policy.onlyFor = work.readConditions("policy "+document.Name, document.OnlyFor, subjectsOfPolicies)
	policy.except = work.readConditions("policy "+document.Name, document.Except, subjectsOfPolicies)
	return policy
}

func (work *preparation) readCheck(group GuardrailGroupDocument, document CheckDocument) PolicyCheck {
	check, err := ReadCheck(document)
	if err != nil {
		work.refuse("group %s: %v", group.Name, err)
		return check
	}
	if check.AsksOutside() {
		check.Model = work.models[document.ModelID]
		check.IsBroken = check.Model == nil || check.Model.Kind != kindsToAsk[check.Kind]
	}
	return check
}

var kindsToAsk = map[guardrails.CheckKind]ModelKind{guardrails.Harmful: Moderation, guardrails.Web: Service}

// ReadCheck prepares one check, without the model that it may need.
func ReadCheck(document CheckDocument) (PolicyCheck, error) {
	check := PolicyCheck{
		WhenFound: Action(document.WhenFound), PassesIfFailed: document.IfItFails == "pass", Labels: document.List, Categories: document.List,
	}
	switch check.WhenFound {
	case Refuse, Note:
	case Hide:
		if !canHide[guardrails.CheckKind(document.Kind)] {
			check.WhenFound = Refuse
		}
	default:
		return check, fmt.Errorf("there is no action %q", document.WhenFound)
	}
	ready, err := guardrails.NewCheck(guardrails.Rule{
		Kind: guardrails.CheckKind(document.Kind), List: document.List, Patterns: document.Patterns, Longest: document.Longest,
	})
	if ready == nil {
		return check, err
	}
	check.Check, check.IsBroken = ready, err != nil
	return check, nil
}
