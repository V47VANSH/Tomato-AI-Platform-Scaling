package guardrails

import (
	"unicode"
	"unicode/utf8"
)

// plainText is a text in which every digit, dash and space is written in the usual way, and invisible signs are gone:
//
//	"９८७६５-43210" and "98765<invisible>-43210"  become  "98765-43210"
//
// Otherwise a phone number typed on a Hindi keyboard would not be recognised. The text itself is not changed: starts
// says where each byte came from, so that exactly what the caller wrote can be replaced.
type plainText struct {
	text     string
	original string
	starts   []int // for each byte of text: its place in the original. nil: both are the same
}

func makePlain(original string) plainText {
	if isASCII(original) {
		return plainText{text: original, original: original} // nearly all texts in English. Nothing to do
	}
	starts := make([]int, 0, len(original))
	text := make([]byte, 0, len(original))
	for position := 0; position < len(original); {
		// A "rune" is Go's name for one sign. In UTF-8 it takes one to four bytes.
		sign, size := utf8.DecodeRuneInString(original[position:])
		if usual, isKnown := usualSign(sign); isKnown {
			if usual != 0 {
				text = append(text, usual)
				starts = append(starts, position)
			}
		} else {
			for offset := range size {
				text = append(text, original[position+offset])
				starts = append(starts, position+offset)
			}
		}
		position += size
	}
	return plainText{text: string(text), original: original, starts: starts}
}

// inOriginal turns a place in the plain text into the place in what the caller wrote.
func (plain plainText) inOriginal(found span) span {
	if plain.starts == nil {
		return found
	}
	last := plain.starts[found.end-1]
	_, size := utf8.DecodeRuneInString(plain.original[last:]) // ९ takes three bytes there, and 9 one byte here
	return span{plain.starts[found.start], last + size}
}

const fullWidth = 0xFEE0 // how far the wide letters of East Asian keyboards are from the usual ones: Ａ and A

// usualSign returns the usual way to write a sign, or 0 if it is invisible. isKnown is false for signs that stay as they are.
func usualSign(sign rune) (usual byte, isKnown bool) {
	if sign < utf8.RuneSelf {
		return 0, false // it is usual already
	}
	if value, isDigit := valueOfDigit(sign); isDigit {
		return '0' + value, true
	}
	switch {
	case unicode.Is(unicode.Cf, sign): // invisible, such as the "zero width space"
		return 0, true
	case unicode.Is(unicode.Zs, sign): // the space that does not break a line, and others
		return ' ', true
	case unicode.Is(unicode.Pd, sign): // long and short dashes
		return '-', true
	case sign >= '!'+fullWidth && sign <= '~'+fullWidth:
		return byte(sign - fullWidth), true
	}
	return 0, false
}

// valueOfDigit returns 9 for ९. Each writing system has its ten digits in a row, beginning with its zero. Go lists these
// rows in unicode.Nd, in one table for small numbers and one for large ones.
func valueOfDigit(sign rune) (value byte, isDigit bool) {
	for _, row := range unicode.Nd.R16 {
		if sign >= rune(row.Lo) && sign <= rune(row.Hi) {
			return byte((sign - rune(row.Lo)) % 10), true
		}
	}
	for _, row := range unicode.Nd.R32 {
		if sign >= rune(row.Lo) && sign <= rune(row.Hi) {
			return byte((sign - rune(row.Lo)) % 10), true
		}
	}
	return 0, false
}

func isASCII(text string) bool {
	for position := range len(text) {
		if text[position] >= utf8.RuneSelf {
			return false
		}
	}
	return true
}
