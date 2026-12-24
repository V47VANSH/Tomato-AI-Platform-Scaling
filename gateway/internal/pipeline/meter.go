package pipeline

import (
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// meter counts what one call to a provider uses. The provider's own count is the right one. It comes at the very end, so
// for an answer that breaks off, or whose caller leaves, we have to count ourselves.
type meter struct {
	model         *config.Model
	questionBytes int
	answerBytes   int
	told          *chat.Usage // by the provider
	said          said        // for the trace
}

// watch looks at a piece that goes by. If the provider ends without a count, ours takes its place, so that the caller sees
// the same numbers as the ledger.
func (meter *meter) watch(chunk *chat.Chunk) {
	for _, choice := range chunk.Choices {
		if choice.Index == 0 { // a trace shows the first one, if the caller asked for several
			meter.said.add(choice.Delta)
		}
		if choice.Delta.Content != nil {
			meter.answerBytes += len(*choice.Delta.Content)
		}
		meter.answerBytes += len(choice.Delta.Reasoning)
		for _, call := range choice.Delta.ToolCalls {
			meter.answerBytes += len(call.Function.Name) + len(call.Function.Arguments)
		}
	}
	if chunk.Usage == nil {
		return
	}
	if chunk.Usage.PromptTokens > 0 { // no question has 0 tokens
		meter.told = chunk.Usage
		return
	}
	counted, _ := meter.used()
	chunk.Usage = &counted
}

func (meter *meter) used() (usage chat.Usage, isEstimated bool) {
	if meter.told != nil {
		return *meter.told, false
	}
	usage.PromptTokens = min(tokensOf(meter.questionBytes), meter.model.Facts.ContextWindow)
	usage.CompletionTokens = tokensOf(meter.answerBytes)
	usage.TotalTokens = usage.PromptTokens + usage.CompletionTokens
	return usage, true
}
