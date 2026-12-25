package config

import "slices"

// DataLevel says how sensitive data is. For a model it is the most sensitive data that may be sent there.
type DataLevel string

// The levels.
const (
	Public       DataLevel = "public"       // anybody may read it
	Internal     DataLevel = "internal"     // everyday work, without personal data
	Confidential DataLevel = "confidential" // personal data, contracts, prices
	Restricted   DataLevel = "restricted"   // payments, health, passwords
)

// UsualDataLevel is the level of a request about which nobody has said anything.
const UsualDataLevel = Internal

var dataLevels = []DataLevel{Public, Internal, Confidential, Restricted} // the least sensitive first

// IsKnown is false for anything but the four levels.
func (level DataLevel) IsKnown() bool {
	return slices.Contains(dataLevels, level)
}

// MayGet says whether data of this level may be sent to a model with that one. A level that nobody has set, or that we do
// not know, may go nowhere: whoever forgets to set it finds out at once, and not when something has leaked.
func (model *Model) MayGet(level DataLevel) bool {
	return level.IsKnown() && slices.Index(dataLevels, level) <= slices.Index(dataLevels, model.DataLevel)
}

// AtLeast returns the more sensitive of two levels. The second one can be empty. An unknown level stays unknown, and so
// goes nowhere.
func (level DataLevel) AtLeast(other DataLevel) DataLevel {
	if level.IsKnown() && slices.Index(dataLevels, other) > slices.Index(dataLevels, level) {
		return other
	}
	return level
}

// LevelOf returns the level of a request. claimed is what the caller says, or empty. An application can have a least level:
// then a caller may say that something is more sensitive, but never less.
func (key *Key) LevelOf(claimed DataLevel) DataLevel {
	switch {
	case claimed == "" && key.LeastLevel == "":
		return UsualDataLevel
	case slices.Index(dataLevels, claimed) < slices.Index(dataLevels, key.LeastLevel): // empty is -1
		return key.LeastLevel
	}
	return claimed
}
