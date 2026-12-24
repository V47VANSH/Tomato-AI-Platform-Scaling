package guardrails

import (
	"fmt"
	"strings"
)

// Hidden knows which placeholder stands for which value. It lives in memory for one request and is never written down:
// whoever has it has the personal data.
type Hidden struct {
	placeholders map[string]string // by value: "98765 43210" -> "[PHONE_1]"
	values       map[string]string // by placeholder
	counts       map[Kind]int
	learned      []learnedValue
}

// learnedValue is personal data that must be hidden wherever it appears.
type learnedValue struct {
	kind Kind
	text string
}

func newHidden() *Hidden {
	return &Hidden{placeholders: map[string]string{}, values: map[string]string{}, counts: map[Kind]int{}}
}

// Counts returns how many different values of each kind were found. This may be written down.
func (hidden *Hidden) Counts() map[Kind]int {
	return hidden.counts
}

// IsEmpty says whether the request had no personal data.
func (hidden *Hidden) IsEmpty() bool {
	return len(hidden.learned) == 0
}

// placeholderFor returns the same placeholder for the same value, so that a model sees who is meant twice.
func (hidden *Hidden) placeholderFor(kind Kind, value string) string {
	if placeholder, isKnown := hidden.placeholders[value]; isKnown {
		return placeholder
	}
	hidden.counts[kind]++
	placeholder := fmt.Sprintf("[%s_%d]", kind, hidden.counts[kind])
	hidden.placeholders[value], hidden.values[placeholder] = placeholder, value
	return placeholder
}

// learn takes note of the personal data in a text, as it is written there and as digits alone: "12345 67890" in a message is
// often 1234567890 in a tool call.
func (hidden *Hidden) learn(text string) {
	for _, found := range findPersonalData(text) {
		value := text[found.start:found.end]
		hidden.learned = append(hidden.learned, learnedValue{found.kind, value})
		if found.kind == Phone || found.kind == Aadhaar {
			hidden.learned = append(hidden.learned, learnedValue{found.kind, digitsOf(value)})
		}
	}
}

func digitsOf(value string) string {
	var digits []byte
	plain := makePlain(value).text
	for position := range len(plain) {
		if isDigit(plain[position]) {
			digits = append(digits, plain[position])
		}
	}
	return string(digits)
}

// hide replaces the personal data of a text, and also every value that was learned elsewhere. A number that was recognised
// only by the word "phone" beside it must not appear in a place without that word.
func (hidden *Hidden) hide(text string) string {
	var clean strings.Builder
	end := 0
	for _, found := range findPersonalData(text) {
		clean.WriteString(text[end:found.start])
		clean.WriteString(hidden.placeholderFor(found.kind, text[found.start:found.end]))
		end = found.end
	}
	clean.WriteString(text[end:])
	return hidden.hideLearned(clean.String())
}

func (hidden *Hidden) hideLearned(text string) string {
	for _, value := range hidden.learned {
		for begin := 0; ; {
			position := strings.Index(text[begin:], value.text)
			if position == -1 {
				break
			}
			found := span{begin + position, begin + position + len(value.text)}
			begin = found.end
			if isWord(text, found) { // not in the middle of a longer number
				placeholder := hidden.placeholderFor(value.kind, value.text)
				text = text[:found.start] + placeholder + text[found.end:]
				begin = found.start + len(placeholder)
			}
		}
	}
	return text
}

// Restore puts the values back into a whole text.
func (hidden *Hidden) Restore(text string) string {
	var restored strings.Builder
	for {
		start := strings.IndexByte(text, '[')
		if start == -1 {
			break
		}
		restored.WriteString(text[:start])
		text = text[start:]
		length := strings.IndexByte(text, ']') + 1 // 0 if there is none
		if value, isOurs := hidden.values[text[:length]]; isOurs {
			restored.WriteString(value)
			text = text[length:]
		} else {
			restored.WriteByte('[')
			text = text[1:]
		}
	}
	restored.WriteString(text)
	return restored.String()
}

// couldBecomePlaceholder says whether a text is the beginning of one of our placeholders: "[", "[PHO" or "[PHONE_1".
func (hidden *Hidden) couldBecomePlaceholder(beginning string) bool {
	for placeholder := range hidden.values {
		if len(beginning) < len(placeholder) && strings.HasPrefix(placeholder, beginning) {
			return true
		}
	}
	return false
}
