package config

import "time"

// Access is what one caller may use, by the names that they write. The control plane works it out from the access lists
// (docs/decisions/0041). Callers with the same access share one value. Here it is only looked up.
type Access struct {
	own      map[string]Permit // what is different for them
	everyone map[string]Permit // what all have. One value for the whole settings

	// The same two for tools and virtual servers, but by their id: they are looked up where their address leads.
	ownTools, toolsOfAll map[string]Permit

	ownPrompts, promptsOfAll map[string]Permit // by their names, which are not those of models
}

// Permit belongs to a name that the caller's team knows, and says whether this caller may use what it stands for.
type Permit struct {
	Model  *Model  // either this one
	Route  *Route  // or this one
	Prompt *Prompt // or this one, in the lists of prompts

	isAllowed bool
	endsAt    *time.Time // nil: it does not end
}

// IsValid says whether the caller may use it now.
func (permit Permit) IsValid(now time.Time) bool {
	return permit.isAllowed && !isOver(permit.endsAt, now)
}

// Find returns false for a name that this caller cannot know. That can also be a name of another team.
func (access *Access) Find(name string) (Permit, bool) {
	if permit, isOwn := access.own[name]; isOwn {
		return permit, true
	}
	permit, isKnown := access.everyone[name]
	return permit, isKnown
}

// MayUse says whether the caller may use a route now, whatever they call it.
func (access *Access) MayUse(route *Route, now time.Time) bool {
	for _, permits := range []map[string]Permit{access.own, access.everyone} {
		for _, permit := range permits {
			if permit.Route == route {
				return permit.IsValid(now)
			}
		}
	}
	return false
}

func isOver(endsAt *time.Time, now time.Time) bool {
	return endsAt != nil && !now.Before(*endsAt)
}
