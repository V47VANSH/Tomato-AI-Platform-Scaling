package pipeline

import (
	"fmt"
	"maps"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// Findings is what the guardrails found. It holds no text of the conversation, so it may be logged.
type Findings struct {
	PersonalData map[guardrails.Kind]int // how many different values of each kind
	BlockedTopic string
	Repairs      int // how often an answer had to be asked for again, because it broke the caller's JSON schema
}

// inspected is a request that may leave Tomato.
type inspected struct {
	original chat.Request // as the caller wrote it

	request chat.Request // without personal data
	hidden  *guardrails.Hidden
	format  *guardrails.Format // nil: the caller made no demand

	// Only for a web service.
	call  *chat.Call       // as it came. The service gets this one
	level config.DataLevel // how sensitive its content makes it. Empty: no more than the caller said
}

// inspect applies the team's guardrails to a request. It comes before everything that could store or send a text. Also a
// refused request gets a trace, so its personal data is hidden in any case.
func inspect(request chat.Request, team *config.Team) (inspected, Findings, *chat.Error) {
	if request.Call != nil {
		return inspectCall(request, team)
	}
	clean, hidden, err := guardrails.HidePersonalData(request)
	if err != nil {
		return inspected{}, Findings{}, chat.InvalidRequest("", "The body is not valid JSON.")
	}
	result, findings := inspected{original: request, request: clean, hidden: hidden}, Findings{PersonalData: hidden.Counts()}
	// In the original text, because a topic could stand inside an email address. Only messages have a topic, so embeddings and
	// the other tasks are never refused for one: those texts are documents, and not what somebody asks.
	if topic := guardrails.FindBlockedTopic(request, team.BlockedTopics); topic != "" {
		findings.BlockedTopic = topic
		return result, findings, chat.BlockedTopic(topic)
	}
	if team.PersonalData == config.RefusePersonalData && !hidden.IsEmpty() {
		return result, findings, refusePersonalData(hidden)
	}
	format, problem := guardrails.ReadFormat(request)
	result.format = format
	return result, findings, problem
}

func refusePersonalData(hidden *guardrails.Hidden) *chat.Error {
	var kinds []string
	for _, kind := range slices.Sorted(maps.Keys(hidden.Counts())) {
		kinds = append(kinds, strings.ToLower(string(kind)))
	}
	return chat.InvalidRequest("messages", fmt.Sprintf("Your team does not send personal data to models. Found: %s.", strings.Join(kinds, ", ")))
}
