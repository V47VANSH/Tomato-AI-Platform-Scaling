package guardrails

import "regexp"

var (
	// 1234 5678 9012, 1234-5678-9012   hardly anything else is written like this
	aadhaarInGroups = regexp.MustCompile(`\d{4}[ .-]\d{4}[ .-]\d{4}`)

	// 2021 2022 2023   the exception: a model cannot compare years that it does not see
	threeYears = regexp.MustCompile(`^(?:19|20)\d\d.(?:19|20)\d\d.(?:19|20)\d\d$`)

	// 234567890124   could also be an order number
	twelveDigits = regexp.MustCompile(`\d{12}`)

	// aadhaarWords match "Aadhaar", "aadhar_no", "Adhar", "UIDAI", "UID: ", "आधार", "यूआईडी", and not "fluid" or "uuid".
	aadhaarWords = regexp.MustCompile(`(?i)a?adhaa?r|uidai|(?:^|[^a-z])uid(?:[^a-z]|$)|आधार|यूआईडी`)
)

// findAadhaars trusts the way a number is written, or a word beside it, or its check digit.
//
// The check digit alone is not enough: most numbers that people invent for a test, such as 1234 5678 9012, have a wrong one
// (docs/decisions/0036).
func findAadhaars(text string, rows []span) []span {
	var found []span
	for _, candidate := range findAlone(text, rows, aadhaarInGroups) {
		if !threeYears.MatchString(text[candidate.start:candidate.end]) || isProven(text, candidate) {
			found = append(found, candidate)
		}
	}
	for _, candidate := range findAlone(text, rows, twelveDigits) {
		if isProven(text, candidate) {
			found = append(found, candidate)
		}
	}
	return found
}

// isProven says whether the check digit is right or a word near the number explains it.
func isProven(text string, candidate span) bool {
	return hasRightCheckDigit(text[candidate.start:candidate.end]) || hasWordNear(text, candidate, aadhaarWords)
}

// The last digit of an Aadhaar number follows from the others by a method called Verhoeff. It notices every single wrong
// digit and every two that are swapped. These are its two tables: how two digits are combined, and how a digit is exchanged
// depending on its place. Both are the same in every book.
var (
	verhoeffCombine = [10][10]byte{
		{0, 1, 2, 3, 4, 5, 6, 7, 8, 9},
		{1, 2, 3, 4, 0, 6, 7, 8, 9, 5},
		{2, 3, 4, 0, 1, 7, 8, 9, 5, 6},
		{3, 4, 0, 1, 2, 8, 9, 5, 6, 7},
		{4, 0, 1, 2, 3, 9, 5, 6, 7, 8},
		{5, 9, 8, 7, 6, 0, 4, 3, 2, 1},
		{6, 5, 9, 8, 7, 1, 0, 4, 3, 2},
		{7, 6, 5, 9, 8, 2, 1, 0, 4, 3},
		{8, 7, 6, 5, 9, 3, 2, 1, 0, 4},
		{9, 8, 7, 6, 5, 4, 3, 2, 1, 0},
	}
	verhoeffExchange = [8][10]byte{
		{0, 1, 2, 3, 4, 5, 6, 7, 8, 9},
		{1, 5, 7, 6, 2, 8, 3, 0, 9, 4},
		{5, 8, 0, 3, 7, 9, 6, 1, 4, 2},
		{8, 9, 1, 6, 0, 4, 3, 5, 2, 7},
		{9, 4, 5, 3, 1, 2, 6, 8, 7, 0},
		{4, 2, 8, 6, 5, 7, 3, 9, 0, 1},
		{2, 7, 9, 3, 8, 0, 6, 4, 1, 5},
		{7, 0, 4, 6, 9, 1, 3, 2, 5, 8},
	}
)

// hasRightCheckDigit goes from the last digit to the first and skips what stands between them. The result of a right number
// is 0.
func hasRightCheckDigit(number string) bool {
	var result byte
	place := 0
	for position := len(number) - 1; position >= 0; position-- {
		if !isDigit(number[position]) {
			continue
		}
		result = verhoeffCombine[result][verhoeffExchange[place%8][number[position]-'0']]
		place++
	}
	return result == 0
}
