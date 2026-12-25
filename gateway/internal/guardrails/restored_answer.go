package guardrails

import (
	"slices"

	"tomato-ai-platform/gateway/internal/chat"
)

// RestoreAnswer returns a whole answer with the personal data back in it. The answer that came in is not changed.
func (hidden *Hidden) RestoreAnswer(answer chat.Completion) chat.Completion {
	if len(answer.Original) > 0 && !hidden.IsEmpty() {
		work := changer{change: hidden.Restore}
		answer.Original = work.changeJSON(answer.Original, inText)
	}
	return changeAnswer(answer, hidden.Restore, hidden.Restore)
}

// HideText replaces the personal data of one more text, such as something that the model said.
func (hidden *Hidden) HideText(text string) string {
	hidden.learn(text)
	return hidden.hide(text)
}

// changeAnswer calls one function for every text of an answer and another one for what goes to tools, and returns a copy with
// the results.
func changeAnswer(answer chat.Completion, change, changeArguments func(string) string) chat.Completion {
	answer.Choices = slices.Clone(answer.Choices)
	for position := range answer.Choices {
		message := &answer.Choices[position].Message
		if message.Content != nil {
			text := change(*message.Content)
			message.Content = &text
		}
		message.Reasoning = change(message.Reasoning)
		message.ToolCalls = slices.Clone(message.ToolCalls)
		for number := range message.ToolCalls {
			function := &message.ToolCalls[number].Function
			function.Arguments = changeArguments(function.Arguments)
		}
	}
	return answer
}
