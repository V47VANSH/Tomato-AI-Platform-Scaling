package guardrails

import (
	"regexp"
	"strings"
)

var (
	// asha.rao+food@mail.example.com, आशा@उदाहरण.भारत   \p{L} is a letter of any language, \p{M} a sign on one, \p{N} a digit
	emailShape = regexp.MustCompile(`[\p{L}\p{M}\p{N}._%+-]+@[\p{L}\p{M}\p{N}-]+(?:\.[\p{L}\p{M}\p{N}-]+)+`)

	// ABCDE1234F, abcde1234f
	panShape = regexp.MustCompile(`[A-Za-z]{5}\d{4}[A-Za-z]`)

	// ABCDE 1234 F, ABCDE-1234-F   only in capitals, because "table 2024 a" is ordinary text
	panInGroups = regexp.MustCompile(`[A-Z]{5}[ -]\d{4}[ -][A-Z]`)
)

func findEmails(text string, _ []span) []span {
	if !strings.Contains(text, "@") {
		return nil
	}
	return findAll(text, emailShape)
}

func findPANs(text string, _ []span) []span {
	var found []span
	for _, digits := range findFourDigits(text) {
		if !hasLetterBefore(text, digits.start) {
			continue
		}
		surroundings := span{max(0, digits.start-6), min(len(text), digits.end+2)} // five letters and a space, a space and a letter
		for _, shape := range []*regexp.Regexp{panShape, panInGroups} {
			for _, place := range findAll(text[surroundings.start:surroundings.end], shape) {
				candidate := span{surroundings.start + place.start, surroundings.start + place.end}
				if isWord(text, candidate) {
					found = append(found, candidate)
				}
			}
		}
	}
	return found
}

// hasLetterBefore looks at the sign before the digits, or at the one before a space or dash.
func hasLetterBefore(text string, start int) bool {
	before := strings.TrimRight(text[max(0, start-2):start], " -")
	return before != "" && isLetter(before[len(before)-1])
}

// findFourDigits returns the places with exactly four digits and something behind them, because a PAN ends with a letter.
// Like findRows, it saves most of the search.
func findFourDigits(text string) []span {
	var found []span
	digits := 0
	for position := range len(text) {
		if isDigit(text[position]) {
			digits++
			continue
		}
		if digits == 4 {
			found = append(found, span{position - 4, position})
		}
		digits = 0
	}
	return found
}

// isWord says whether no letter or digit touches the finding: in "XABCDE1234F" there is no PAN.
func isWord(text string, found span) bool {
	touches := func(sign byte) bool { return isLetter(sign) || isDigit(sign) }
	return (found.start == 0 || !touches(text[found.start-1])) && (found.end == len(text) || !touches(text[found.end]))
}
