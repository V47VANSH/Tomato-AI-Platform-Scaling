package config

import "slices"

// Limit is one line that somebody has drawn: "each person may spend ₹200 a day". Many can count for one request, and it must
// fit into all of them (docs/decisions/0052).
type Limit struct {
	ID         string
	Name       string
	IsCompanys bool // the Platform team made it, for other teams too
	ForEach    Counted
	Budget     Budget
	OnlyWarns  bool // nobody is refused, but somebody is told

	onlyFor []Condition // all of them must hold
	except  []Condition // if one of them holds, the limit does not count
}

// Counted says whose use is added up. Each one has the whole limit for itself.
type Counted string

// What can be counted.
const (
	Together        Counted = "together" // all requests that the limit is for, in one sum
	EachTeam        Counted = "team"
	EachPerson      Counted = "person"
	EachApplication Counted = "application"
	EachModel       Counted = "model"
	EachProvider    Counted = "provider" // each provider account, with all its models
)

var knownCounted = []Counted{Together, EachTeam, EachPerson, EachApplication, EachModel, EachProvider}

// A limit can also ask which provider account it is. For a policy that is not known when it looks at the question.
var subjectsOfLimits = append(slices.Clone(subjectsOfPolicies), AboutProvider)

// CountedLimit is a limit together with the one whom a request counts for.
type CountedLimit struct {
	*Limit
	Subject string // such as "person:4f0c…"
}

// FindLimits returns the limits that count for a request, whichever model answers it.
func (team *Team) FindLimits(situation Situation) []CountedLimit {
	return team.findLimits(situation, false)
}

// FindModelLimits returns those that also ask which model or which provider account it is. The situation has exactly one of each.
func (team *Team) FindModelLimits(situation Situation) []CountedLimit {
	return team.findLimits(situation, true)
}

func (team *Team) findLimits(situation Situation, areAboutModel bool) []CountedLimit {
	var found []CountedLimit
	for _, limit := range team.Limits {
		if limit.isAboutModel() != areAboutModel || !suits(situation, limit.onlyFor, limit.except) {
			continue
		}
		if subject := limit.subjectOf(situation); subject != "" {
			found = append(found, CountedLimit{Limit: limit, Subject: subject})
		}
	}
	return found
}

func (limit *Limit) isAboutModel() bool {
	isAboutIt := func(condition Condition) bool {
		return condition.About == AboutModel || condition.About == AboutProvider
	}
	return limit.ForEach == EachModel || limit.ForEach == EachProvider || slices.ContainsFunc(limit.onlyFor, isAboutIt) || slices.ContainsFunc(limit.except, isAboutIt)
}

// subjectOf returns nothing if the request has nobody of this kind: a program is not a person.
func (limit *Limit) subjectOf(situation Situation) string {
	key := situation.Key
	switch limit.ForEach {
	case EachTeam:
		return "team:" + key.Team.ID
	case EachPerson:
		if person := key.Person(); person != "" {
			return "person:" + person
		}
		return ""
	case EachApplication:
		if key.OwnerKind != OwnedByPerson { // an agent is an application too
			return "application:" + key.Team.ID + ":" + key.Application
		}
		return ""
	case EachModel:
		return "model:" + situation.Models[0]
	case EachProvider:
		return "provider:" + situation.Provider
	}
	return string(Together)
}

// addLimits gives each team the limits that count for it.
func (work *preparation) addLimits(limits []LimitDocument) {
	for _, document := range limits {
		limit := work.readLimit(document)
		work.forTeams("limit "+document.Name, document.IsForAll, document.TeamIDs, func(team *Team) {
			team.Limits = append(team.Limits, limit)
		})
	}
}

func (work *preparation) readLimit(document LimitDocument) *Limit {
	whose := "limit " + document.Name
	if !slices.Contains(knownCounted, Counted(document.ForEach)) {
		work.refuse("%s counts for each unknown %q", whose, document.ForEach)
	}
	if !slices.Contains(knownPeriods, Period(document.Period)) {
		work.refuse("%s has the unknown period %q", whose, document.Period)
	}
	return &Limit{
		ID: document.ID, Name: document.Name, IsCompanys: document.IsCompanys, ForEach: Counted(document.ForEach), OnlyWarns: document.OnlyWarns,
		Budget: Budget{Period: Period(document.Period), MicroRupees: document.MicroRupees, Tokens: document.Tokens, Requests: document.Requests},
		// The same questions as for policies, and one more.
		onlyFor: work.readConditions(whose, document.OnlyFor, subjectsOfLimits),
		except:  work.readConditions(whose, document.Except, subjectsOfLimits),
	}
}

// forTeams calls give for each team that something is meant for.
func (work *preparation) forTeams(whose string, isForAll bool, ids []string, give func(*Team)) {
	if isForAll {
		for _, team := range work.teams {
			give(team)
		}
		return
	}
	for _, id := range ids {
		if team := work.teams[id]; team != nil {
			give(team)
		} else {
			work.refuse("%s is for the unknown team %s", whose, id)
		}
	}
}
