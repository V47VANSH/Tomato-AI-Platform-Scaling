package cache

import (
	"slices"
	"strings"
	"unicode"
)

// Most of the time, two questions that ask the same differ only in politeness: "Hello, can you tell me what X is?" and "What
// is X?". That can be seen from the words, without asking a model. An unknown word, a number or a name always counts, in every
// language. If anything else differs, a model has to decide (cache.go).

// rewrites are different ways to begin the same question. The longer ones come before those that they begin with.
var rewrites = readRewrites(`
	what is the best way to = how
	what is the way to = how
	what do i have to do to = how
	what do i need to do to = how
	what should i do to = how
	what must i do to = how
	how am i able to = how
	how do i = how
	how can i = how
	how could i = how
	how would i = how
	how should i = how
	how do we = how
	how can we = how
	how does one = how
	how to = how
	how does = how
	how do = how

	is it possible for me to = can
	is it possible to = can
	am i able to = can
	can i = can
	could i = can

	can you please tell me =
	could you please tell me =
	can you tell me =
	could you tell me =
	i would like to know =
	i want to know =
	do you know =
	tell me about =
	tell me =
	can you please explain =
	could you please explain =
	can you explain =
	could you explain =
	explain to me =
	explain =
	can you describe =
	could you describe =
	describe =
	can you please =
	could you please =
	would you please =
	can you =
	could you =

	what does = what
	what do = what
	what is =
	what are =
`)

type rewrite struct{ from, to []string }

func readRewrites(lines string) (all []rewrite) {
	for line := range strings.Lines(lines) {
		if from, to, isRewrite := strings.Cut(line, "="); isRewrite {
			all = append(all, rewrite{strings.Fields(from), strings.Fields(to)})
		}
	}
	return all
}

// harmless words change nothing about what a question asks.
var harmless = setOf("a an the please kindly hi hello hey is are do does your")

// sameWords are other spellings, and a few words that always mean the same.
var sameWords = map[string]string{
	"what's": "what is", "whats": "what is", "how's": "how is", "where's": "where is", "who's": "who is", "when's": "when is",
	"e-mail": "email", "summarize": "summarise", "color": "colour", "favorite": "favourite", "cancelation": "cancellation",
	"purchase": "buy", "begin": "start",
}

// meaningOf returns the words that carry the meaning of a question. Two questions with the same ones, in the same order, ask
// the same.
func meaningOf(question string) []string {
	words := splitWords(question)
	var kept []string
	for position := 0; position < len(words); {
		if from, to := findRewrite(words[position:]); from > 0 {
			kept = append(kept, to...)
			position += from
			continue
		}
		kept = append(kept, words[position])
		position++
	}

	isHow := len(kept) > 0 && kept[0] == "how"
	meaning := kept[:0]
	for position, word := range kept {
		isLast := position == len(kept)-1
		switch {
		case word == "a" && isLast: // "what is vitamin a"
		case harmless[word] || (isHow && word == "my"): // "how do I reset my password" is not about one password
			continue
		}
		meaning = append(meaning, withoutPlural(word))
	}
	return meaning
}

// signs around a word that say nothing. Inside a word they stay, and so do all others: "-5", "50%", "c++" and "₹500".
const (
	signsBefore = "\"'(“‘"
	signsAfter  = ".,!?;:\"')”’…।"
)

func splitWords(text string) (words []string) {
	for number, word := range strings.Fields(strings.ReplaceAll(text, "’", "'")) {
		word = strings.TrimRight(strings.TrimLeft(word, signsBefore), signsAfter)
		if word == "" {
			continue
		}
		if word == "A" && number > 0 { // a name: "plan A". The capital letter keeps it apart from the small word
			words = append(words, word)
			continue
		}
		word = strings.ToLower(word)
		if other, isKnown := sameWords[word]; isKnown {
			words = append(words, strings.Fields(other)...)
			continue
		}
		words = append(words, word)
	}
	return words
}

// findRewrite looks whether these words begin with one of the known phrases. from: how many words it has.
func findRewrite(words []string) (from int, to []string) {
	for _, rewrite := range rewrites {
		if len(words) >= len(rewrite.from) && slices.Equal(words[:len(rewrite.from)], rewrite.from) {
			return len(rewrite.from), rewrite.to
		}
	}
	return 0, nil
}

// withoutPlural: "refunds" becomes "refund" and "means" becomes "mean".
func withoutPlural(word string) string {
	if len(word) <= 3 || strings.ContainsAny(word, "'0123456789") {
		return word
	}
	for _, ending := range []string{"ss", "us", "is"} { // "address", "status" and "analysis" are no plurals
		if strings.HasSuffix(word, ending) {
			return word
		}
	}
	return strings.TrimSuffix(word, "s")
}

var (
	ownWords  = setOf("my mine myself mera meri mere mujhe मेरा मेरी मेरे मुझे")
	beforeI   = setOf("am was did have had will") // "was I charged twice?"
	howWords  = setOf("how kaise कैसे")
	amountsOf = setOf("much many long far soon often late old") // "how much is my refund?"
)

// asksAboutCaller says whether the answer probably depends on who is asking: "where is my order?". How something is done is
// the same for all: "how do I cancel my order?".
func asksAboutCaller(question string) bool {
	words := splitWords(question)
	isAboutThem := false
	for position, word := range words {
		if howWords[word] && (position+1 == len(words) || !amountsOf[words[position+1]]) {
			return false
		}
		if ownWords[word] || (word == "i" && position > 0 && beforeI[words[position-1]]) {
			isAboutThem = true
		}
	}
	return isAboutThem
}

// numbersIn returns all words with a digit. "Refund order 1042" and "refund order 1043" must never meet, whatever a model says.
func numbersIn(question string) (numbers []string) {
	for _, word := range splitWords(question) {
		if strings.ContainsFunc(word, unicode.IsDigit) {
			numbers = append(numbers, word)
		}
	}
	return numbers
}

func setOf(words string) map[string]bool {
	set := map[string]bool{}
	for word := range strings.FieldsSeq(words) {
		set[word] = true
	}
	return set
}
