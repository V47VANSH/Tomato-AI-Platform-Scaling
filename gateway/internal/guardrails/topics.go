package guardrails

import (
	"encoding/json/v2"
	"regexp"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// FindBlockedTopic returns the first of a team's blocked topics that a user of the request names, or "" if there is none.
// For common topics, such as politics, related words count as well: "election".
//
// Only what users say counts. A team's own instruction "do not talk about politics" must not block every request.
func FindBlockedTopic(request chat.Request, topics []string) string {
	if len(topics) == 0 {
		return ""
	}
	for _, message := range request.Messages {
		if message.Role != "user" {
			continue
		}
		if topic := findTopic(strings.Join(readTexts(message), "\n"), topics); topic != "" {
			return topic
		}
	}
	return ""
}

// findTopic returns the first of the topics that a text names, or "".
func findTopic(text string, topics []string) string {
	words := splitWords(text)
	isUsed := map[string]bool{}
	for _, word := range words {
		isUsed[word] = true
	}
	for _, topic := range topics {
		for _, wanted := range phrasesOf(topic) {
			// A topic of signs only, such as "!!!", has no words and would block everything.
			// The question about the first word is quick, and for nearly all of them its answer is no.
			if len(wanted) > 0 && isUsed[wanted[0]] && containsWords(words, wanted) {
				return topic
			}
		}
	}
	return ""
}

// readTexts returns the texts of a message. Its content is one text, or a list of parts, of which some are texts.
func readTexts(message chat.Message) []string {
	var text string
	if json.Unmarshal(message.Content, &text) == nil {
		return []string{text}
	}
	var parts []struct {
		Text string `json:"text"`
	}
	_ = json.Unmarshal(message.Content, &parts) // anything else has no text, and the provider will say what is wrong
	var texts []string
	for _, part := range parts {
		texts = append(texts, part.Text)
	}
	return texts
}

// word matches "politics", "COVID19", "चुनाव". \p{L} is a letter of any language, \p{M} a sign on one, \p{N} a digit.
var word = regexp.MustCompile(`[\p{L}\p{M}\p{N}]+`)

// splitWords returns the words of a text in a form in which they can be compared:  "Medical-ADVICES!" -> medical, advice
func splitWords(text string) []string {
	words := word.FindAllString(strings.ToLower(makePlain(text).text), -1)
	for position := range words {
		words[position] = withoutPlural(words[position])
	}
	return words
}

// withoutPlural makes "weapons" and "weapon" the same. Other forms, such as "political" for "politics", need the meaning
// and not a rule.
func withoutPlural(word string) string {
	const shortest = 4 // "gas" and "bus" are no plurals
	if len(word) < shortest || strings.HasSuffix(word, "ss") {
		return word
	}
	return strings.TrimSuffix(word, "s")
}

// containsWords says whether the wanted words stand in the text next to each other and in this order.
func containsWords(text, wanted []string) bool {
	for start := 0; start+len(wanted) <= len(text); start++ {
		if slices.Equal(text[start:start+len(wanted)], wanted) {
			return true
		}
	}
	return false
}
