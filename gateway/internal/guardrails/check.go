package guardrails

import (
	"fmt"
	"net/url"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"
)

// This file is for the checks that people put together in the console (docs/decisions/0050). Each one looks for one kind of
// thing in a text. Who gets checked, where and what happens then is the business of a policy, in internal/config.

// CheckKind says what a check looks for.
type CheckKind string

// The kinds that find something by themselves. Two more ask somebody else, and one looks at labels and not at texts:
// internal/pipeline does that.
const (
	PersonalData       CheckKind = "personal_data"
	Topics             CheckKind = "topics"
	Secrets            CheckKind = "secrets"
	Words              CheckKind = "words" // the team's own words and patterns
	HiddenInstructions CheckKind = "hidden_instructions"
	SQL                CheckKind = "sql" // that changes data
	Code               CheckKind = "code"
	Links              CheckKind = "links" // to websites that are not on the list
	Length             CheckKind = "length"

	Labels  CheckKind = "labels"  // that the caller must send
	Harmful CheckKind = "harmful" // a moderation model decides
	Web     CheckKind = "web"     // the company's own program decides, at a web address
)

// Rule is how somebody described a check. Which fields count depends on the kind.
type Rule struct {
	Kind     CheckKind
	List     []string // topics, words, allowed websites, or kinds of personal data
	Patterns []string // regular expressions, for Words
	Longest  int      // letters, for Length
}

// Check looks for one kind of thing.
type Check struct {
	Kind CheckKind
	Sign string // stands in the place of what was hidden

	find    func(text string) []span
	longest int // only for Length
}

// NewCheck prepares a check. It fails for a pattern that Go cannot read.
func NewCheck(rule Rule) (*Check, error) {
	check := &Check{Kind: rule.Kind, Sign: "[REMOVED]", longest: rule.Longest}
	switch rule.Kind {
	case PersonalData:
		check.find = personalDataFinder(rule.List)
		check.Sign = "[PERSONAL DATA]"
	case Topics:
		check.find = topicFinder(rule.List)
	case Secrets:
		check.find, check.Sign = findSecrets, "[SECRET]"
	case Words:
		return check, check.prepareWords(rule)
	case HiddenInstructions:
		check.find = finderOf(hiddenInstructions)
	case SQL:
		check.find = finderOf(changingSQL)
	case Code:
		check.find = finderOf(code)
	case Links:
		check.find, check.Sign = linkFinder(rule.List), "[LINK]"
	case Length:
		check.find = func(text string) []span {
			if utf8.RuneCountInString(text) <= rule.Longest {
				return nil
			}
			return wholeOf(text)
		}
	case Labels, Harmful, Web:
	default:
		return nil, fmt.Errorf("there is no check %q", rule.Kind)
	}
	return check, nil
}

// ReadsEverything says whether a check looks at the whole request, and not only at what users write. A key is as secret in an
// instruction as in a question. But an instruction may name a topic that users may not.
func (check *Check) ReadsEverything() bool {
	return check.Kind == Secrets || check.Kind == Words || check.Kind == PersonalData
}

// Find returns what a text has of it, as it is written there.
func (check *Check) Find(text string) []string {
	var values []string
	for _, found := range check.find(text) {
		values = append(values, text[found.start:found.end])
	}
	return values
}

// IsTooLong says whether a text is too long together with what came before it. Only a check of the length has a limit.
func (check *Check) IsTooLong(text string, before int) bool {
	return check.Kind == Length && before+utf8.RuneCountInString(text) > check.longest
}

// Hide returns the text with a sign in the place of everything that was found, and how much that was.
func (check *Check) Hide(text string) (clean string, count int) {
	var written strings.Builder
	end := 0
	for _, found := range check.find(text) {
		if found.start < end {
			continue // it lies in the one before
		}
		written.WriteString(text[end:found.start])
		written.WriteString(check.Sign)
		end = found.end
		count++
	}
	if count == 0 {
		return text, 0
	}
	written.WriteString(text[end:])
	return written.String(), count
}

func wholeOf(text string) []span {
	return []span{{0, len(text)}}
}

func personalDataFinder(kinds []string) func(string) []span {
	return func(text string) []span {
		var spans []span
		for _, found := range findPersonalData(text) {
			if len(kinds) == 0 || slices.Contains(kinds, strings.ToLower(string(found.kind))) {
				spans = append(spans, found.span)
			}
		}
		return spans
	}
}

func topicFinder(topics []string) func(string) []span {
	return func(text string) []span {
		if findTopic(text, topics) == "" {
			return nil
		}
		return wholeOf(text) // a topic is about all of it
	}
}

// finderOf looks for several shapes in the plain form of a text, so that ｄｒｏｐ is a drop too.
func finderOf(shapes []*regexp.Regexp) func(string) []span {
	return func(text string) []span {
		plain := makePlain(text)
		var spans []span
		for _, shape := range shapes {
			for _, found := range findAll(plain.text, shape) {
				if found.start < found.end { // a pattern such as "x*" finds nothing everywhere
					spans = append(spans, plain.inOriginal(found))
				}
			}
		}
		return inOrder(spans)
	}
}

func inOrder(spans []span) []span {
	slices.SortFunc(spans, func(a, b span) int {
		if a.start != b.start {
			return a.start - b.start
		}
		return b.end - a.end // the longer one first
	})
	return spans
}

// prepareWords turns words into one pattern each. A word counts wherever it stands alone, in small and capital letters.
func (check *Check) prepareWords(rule Rule) error {
	var words, patterns []*regexp.Regexp
	for _, word := range rule.List {
		words = append(words, regexp.MustCompile(`(?i)`+regexp.QuoteMeta(strings.TrimSpace(word))))
	}
	for _, pattern := range rule.Patterns {
		shape, err := regexp.Compile(pattern)
		if err != nil {
			return err
		}
		patterns = append(patterns, shape)
	}
	findWords, findPatterns := finderOf(words), finderOf(patterns)
	check.find = func(text string) []span {
		alone := slices.DeleteFunc(findWords(text), func(found span) bool { return !isWordAlone(text, found) })
		return inOrder(append(alone, findPatterns(text)...))
	}
	return nil
}

// isWordAlone also works for Hindi, which the \b of a pattern does not.
func isWordAlone(text string, found span) bool {
	before, _ := utf8.DecodeLastRuneInString(text[:found.start])
	after, _ := utf8.DecodeRuneInString(text[found.end:])
	return !isPartOfWord(before) && !isPartOfWord(after)
}

func isPartOfWord(sign rune) bool {
	return sign != utf8.RuneError && (unicode.IsLetter(sign) || unicode.IsDigit(sign) || unicode.IsMark(sign))
}

var link = regexp.MustCompile(`(?i)\b(?:https?://|www\.)[^\s<>"'\\)\]}]+`)

// linkFinder finds links to all websites but these. "tomato.example" also allows "help.tomato.example".
func linkFinder(allowed []string) func(string) []span {
	isAllowed := func(address string) bool {
		if !strings.Contains(address, "://") {
			address = "https://" + address
		}
		read, err := url.Parse(address)
		if err != nil {
			return false
		}
		host := strings.TrimSuffix(strings.ToLower(read.Hostname()), ".")
		return slices.ContainsFunc(allowed, func(website string) bool {
			website = strings.ToLower(website)
			return host == website || strings.HasSuffix(host, "."+website)
		})
	}
	return func(text string) []span {
		return slices.DeleteFunc(findAll(text, link), func(found span) bool { return isAllowed(text[found.start:found.end]) })
	}
}
