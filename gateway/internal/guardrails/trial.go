package guardrails

import "regexp"

// hiddenBefore finds the signs that stand in a trace in the place of what we took out. Somebody who tries a check on past
// requests wants to know how often it would have found something, and the thing itself is gone.
var hiddenBefore = map[CheckKind]*regexp.Regexp{
	Secrets:      regexp.MustCompile(`\[SECRET\]`),
	PersonalData: regexp.MustCompile(`\[(?:PHONE|EMAIL|AADHAAR|PAN)_\d+\]`),
}

// CountInTrace says how much a check would have found in a text that comes from a trace.
func (check *Check) CountInTrace(text string) int {
	count := len(check.Find(text))
	if signs := hiddenBefore[check.Kind]; signs != nil {
		count += len(signs.FindAllString(text, -1))
	}
	return count
}
