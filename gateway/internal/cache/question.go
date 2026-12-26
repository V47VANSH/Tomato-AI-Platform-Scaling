// Package cache keeps answers for a while, and gives them to the next one who asks the same in other words.
//
// A wrong answer costs more than a miss, so whenever there is a doubt, it is a miss (docs/decisions/0009 and 0064).
package cache

import (
	"crypto/sha256"
	"encoding/json/v2"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// longestQuestion is how many words a question may have. In a longer text, two versions can differ in a small word that
// matters, and no model would notice.
const longestQuestion = 60

// highestTemperature is where a caller begins to want another answer each time.
const highestTemperature = 0.3

// Question is what the cache has to know about a request.
type Question struct {
	TeamID string
	Text   string // the last message. Everything before it is part of the place

	// place is where answers to this question can be: a hash of everything that must be the same, which is the whole request
	// without its last message, and the numbers in that one.
	place [sha256.Size]byte

	words      string // that carry the meaning
	isOnlySame bool   // it is no short question. Only the very same text will do

	meaning []float32 // from the embedder, once a search has needed it. Then the answer is kept without asking again
}

// Setting is what is not in the request itself, and yet decides about its answer.
type Setting struct {
	Route     string   `json:"route"` // its id
	DataLevel string   `json:"data_level"`
	Policies  []string `json:"policies"` // their ids
}

// allowed are the fields of a request that we do not read, but that only shape one ordinary answer. With any other one, the
// answer could have something in it that we do not keep.
var allowed = setOf("user safety_identifier top_p seed stop presence_penalty frequency_penalty reasoning_effort verbosity metadata service_tier prompt_cache_key parallel_tool_calls store")

// ReadQuestion returns false if this request must not get an answer from the cache, and its answer must not be kept.
func ReadQuestion(teamID string, request chat.Request, setting Setting) (Question, bool) {
	if request.Task != "" || request.Call != nil || request.Original != nil || len(request.Tools) > 0 || len(request.Messages) == 0 {
		return Question{}, false
	}
	if request.Temperature != nil && *request.Temperature > highestTemperature {
		return Question{}, false
	}
	others := map[string]any{}
	if len(request.Unknown) > 0 && json.Unmarshal(request.Unknown, &others) != nil {
		return Question{}, false
	}
	for name := range others {
		if !allowed[name] {
			return Question{}, false
		}
	}
	for _, message := range request.Messages {
		if message.Role == "tool" || message.Role == "function" {
			return Question{}, false
		}
	}

	last := request.Messages[len(request.Messages)-1]
	text, isText := readText(last)
	if !isText || last.Role != "user" {
		return Question{}, false
	}
	hasUser := others["user"] != nil || others["safety_identifier"] != nil
	if !hasUser && asksAboutCaller(text) {
		return Question{}, false
	}

	meaning := meaningOf(text)
	// A line break is a sign of code, a list or a document.
	isOnlySame := len(meaning) == 0 || len(meaning) > longestQuestion || strings.Contains(strings.TrimSpace(text), "\n")
	mustAgree := numbersIn(text)
	if isOnlySame {
		mustAgree = []string{text}
	}
	request.Messages = request.Messages[:len(request.Messages)-1]
	request.Stream, request.StreamOptions, request.Unknown = false, nil, nil
	whole, err := json.Marshal(struct {
		Setting   Setting        `json:"setting"`
		Request   chat.Request   `json:"request"`
		Others    map[string]any `json:"others"`
		MustAgree []string       `json:"must_agree"`
	}{setting, request, others, mustAgree}, json.Deterministic(true)) // maps in a fixed order, or the hash would change
	if err != nil {
		return Question{}, false
	}
	return Question{TeamID: teamID, Text: text, place: sha256.Sum256(whole), words: strings.Join(meaning, " "), isOnlySame: isOnlySame}, true
}

// readText returns the text of a message, also if it is written as a list of parts. false: there is something else in it, such
// as a picture.
func readText(message chat.Message) (text string, isText bool) {
	if json.Unmarshal(message.Content, &text) == nil {
		return text, text != ""
	}
	var parts []struct {
		Type string `json:"type"`
		Text string `json:"text"`
	}
	if json.Unmarshal(message.Content, &parts) != nil || len(parts) == 0 {
		return "", false
	}
	var texts []string
	for _, part := range parts {
		if part.Type != "text" {
			return "", false
		}
		texts = append(texts, part.Text)
	}
	text = strings.Join(texts, "\n")
	return text, text != ""
}
