package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Everything here repairs a habit that one of the recordings in testdata/ shows. Each repair does nothing to an answer
// that is already right, so all providers get all of them and none needs a list of its habits.

const (
	thoughtBegins = "<thought>"
	thoughtEnds   = "</thought>"
)

// repairAnswer brings a whole answer into OpenAI's form.
func repairAnswer(answer *chat.Completion) {
	// "range" copies each element, so a change has to go through its position to reach the original.
	for position := range answer.Choices {
		choice := &answer.Choices[position]
		if len(choice.Message.ToolCalls) > 0 {
			choice.FinishReason = correctFinish(choice.FinishReason)
		}
		moveThoughtOut(&choice.Message)
	}
	countReasoning(&answer.Usage)
}

// correctFinish is for answers with a tool call. Gemini ends them with "stop", and an agent would then believe that the
// answer is finished and never run the tool.
func correctFinish(reason string) string {
	if reason == chat.FinishedSpeaking {
		return chat.FinishedWithTools
	}
	return reason
}

// moveThoughtOut moves what Gemma thought out of its answer: "<thought>The user asks…</thought>A refund is…".
func moveThoughtOut(message *chat.AnswerMessage) {
	if message.Content == nil {
		return
	}
	inside, found := strings.CutPrefix(*message.Content, thoughtBegins)
	if !found || !isMarkedAsThought(message.Unknown) {
		return
	}
	// If the end is missing, the model ran out of tokens while thinking, and all of it is thought.
	thought, spoken, _ := strings.Cut(inside, thoughtEnds)
	message.Reasoning += thought
	message.Content = &spoken
	if spoken == "" && len(message.ToolCalls) > 0 {
		message.Content = nil // OpenAI's form for "calls a tool and says nothing"
	}
}

// isMarkedAsThought looks for Google's mark: {"extra_content": {"google": {"thought": true}}}. The word <thought> alone
// proves nothing, because a team may ask any model to write it.
func isMarkedAsThought(unknownFields jsontext.Value) bool {
	var fields struct {
		ExtraContent struct {
			Google struct {
				Thought bool `json:"thought"`
			} `json:"google"`
		} `json:"extra_content"`
	}
	return json.Unmarshal(unknownFields, &fields) == nil && fields.ExtraContent.Google.Thought
}

// countReasoning adds tokens that Gemma reports only in the total. They are paid for like the rest of the answer.
func countReasoning(usage *chat.Usage) {
	withReasoning := usage.TotalTokens - usage.PromptTokens
	usage.CompletionTokens = max(usage.CompletionTokens, withReasoning)
	// Some servers leave the total out.
	usage.TotalTokens = usage.PromptTokens + usage.CompletionTokens
}
