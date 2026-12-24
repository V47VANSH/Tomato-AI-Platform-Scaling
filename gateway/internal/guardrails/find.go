// Package guardrails checks what goes to a provider and what comes back: personal data, blocked topics and formats.
//
// Everything here takes values and returns values. It asks nobody, so it is quick and can be tested alone.
package guardrails

import (
	"cmp"
	"slices"
	"strings"
)

// Kind is one kind of personal data. It is also the word in the placeholder: [PHONE_1].
type Kind string

// The four kinds that we look for.
const (
	Phone   Kind = "PHONE"
	Email   Kind = "EMAIL"
	Aadhaar Kind = "AADHAAR" // the number of a person in India
	PAN     Kind = "PAN"     // the number of a taxpayer in India
)

// span is a part of a text, from start up to but not including end.
type span struct{ start, end int }

// finding is personal data in a text.
type finding struct {
	span
	kind Kind
}

// finder looks for one way to write one kind.
type finder struct {
	kind Kind

	find func(text string, rows []span) []span // rows: see findRows
}

// finders are in the order of their right to a place: digits inside an email address belong to the address.
var finders = []finder{
	{Email, findEmails},
	{PAN, findPANs},
	{Phone, findPhones},
	{Aadhaar, findAadhaars},
}

// findPersonalData returns all personal data of a text, in the order of the text and without overlaps.
func findPersonalData(original string) []finding {
	plain := makePlain(original)

	rows := findRows(plain.text)
	var findings []finding
	for _, finder := range finders {
		for _, found := range finder.find(plain.text, rows) {
			candidate := finding{plain.inOriginal(found), finder.kind}
			if !overlaps(findings, candidate) {
				findings = append(findings, candidate)
			}
		}
	}
	slices.SortFunc(findings, func(a, b finding) int { return cmp.Compare(a.start, b.start) })
	return findings
}

func overlaps(findings []finding, candidate finding) bool {
	return slices.ContainsFunc(findings, func(other finding) bool {
		return candidate.start < other.end && other.start < candidate.end
	})
}

func countDigits(text string) int {
	count := 0
	for position := range len(text) {
		if isDigit(text[position]) {
			count++
		}
	}
	return count
}

func isDigit(sign byte) bool { return sign >= '0' && sign <= '9' }

// letters are those that names and codes in programs are made of.
const letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"

func isLetter(sign byte) bool { return strings.IndexByte(letters, sign) != -1 }

// standsAlone says whether a number is a number of its own, and not a part of a longer one or of a code:
//
//	"call 9876543210", "mob9876543210"          yes
//	"98765432101", "3f9876543210", "9876543210ab"  no
//	"0.9876543210", "9876543210.50"             no, these are amounts
func standsAlone(text string, found span) bool {
	before, after := text[:found.start], text[found.end:]
	if after != "" && (isDigit(after[0]) || isLetter(after[0])) {
		return false
	}
	if len(after) > 1 && after[0] == '.' && isDigit(after[1]) {
		return false
	}
	if !isDigit(text[found.start]) {
		return true // a plus sign or a bracket always begins a new number
	}
	if len(before) > 1 && before[len(before)-1] == '.' && isDigit(before[len(before)-2]) {
		return false
	}
	beforeWord := strings.TrimRight(before, letters)
	return beforeWord == "" || !isDigit(beforeWord[len(beforeWord)-1])
}
