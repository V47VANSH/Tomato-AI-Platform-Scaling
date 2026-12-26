package guardrails

import (
	"regexp"
	"unicode/utf8"
)

// findAll returns every place that has this shape.
func findAll(text string, shape *regexp.Regexp) []span {
	var found []span
	for _, place := range shape.FindAllStringIndex(text, -1) {
		found = append(found, span{place[0], place[1]})
	}
	return found
}

// findAlone returns the places that have this shape and are numbers of their own.
//
// Regular expressions are slow: with all shapes, 10 KB of ordinary text took 4 ms. So they look only at the rows of digits,
// which findRows finds with a plain loop.
func findAlone(text string, rows []span, shape *regexp.Regexp) []span {
	var found []span
	for _, row := range rows {
		found = append(found, findAloneIn(text, row, shape)...)
	}
	return found
}

// findAloneIn goes on one sign later after a place that does not stand alone, because the right one can begin inside the
// wrong one: "1 98765 43210".
func findAloneIn(text string, row span, shape *regexp.Regexp) []span {
	var found []span
	for begin := row.start; ; {
		place := shape.FindStringIndex(text[begin:row.end])
		if place == nil {
			return found
		}
		candidate := span{begin + place[0], begin + place[1]}
		if standsAlone(text, candidate) {
			found = append(found, candidate)
			begin = candidate.end
		} else {
			begin = candidate.start + 1
		}
	}
}

// fewestDigitsInRow is the shortest phone number that we look for: +290 12345.
const fewestDigitsInRow = 8

// findRows returns the parts of a text that hold only digits and what may stand between them: " (022) 2345-6789 ".
func findRows(text string) []span {
	var rows []span
	start, digits := 0, 0
	for position := 0; position <= len(text); position++ {
		if position < len(text) && belongsToNumber(text[position]) {
			if isDigit(text[position]) {
				digits++
			}
			continue
		}
		if digits >= fewestDigitsInRow {
			rows = append(rows, span{start, position})
		}
		start, digits = position+1, 0
	}
	return rows
}

func belongsToNumber(sign byte) bool {
	switch sign {
	case ' ', '.', '-', '+', '(', ')':
		return true
	}
	return isDigit(sign)
}

// near is how many signs before and after a number we read for a word that explains it: about eight words. Signs and not bytes,
// because a letter in Hindi has three bytes.
const near = 48

// hasWordNear says whether one of the words stands near the finding, before or after it.
func hasWordNear(text string, found span, words *regexp.Regexp) bool {
	return words.MatchString(endOf(text[:found.start])) || words.MatchString(beginningOf(text[found.end:]))
}

// endOf returns the last signs of a text, as many as we read.
func endOf(text string) string {
	start := len(text)
	for range near {
		_, size := utf8.DecodeLastRuneInString(text[:start])
		start -= size // 0 at the beginning of the text
	}
	return text[start:]
}

func beginningOf(text string) string {
	end := 0
	for range near {
		_, size := utf8.DecodeRuneInString(text[end:])
		end += size
	}
	return text[:end]
}
