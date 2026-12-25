package pipeline

import (
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// mostTokens is more than any request can have: a question is 10 MB at most, and a token at least one byte.
const mostTokens = 10_000_000

// meter counts what one call to a provider uses. The provider's own count is the right one. It comes at the very end, so
// for an answer that breaks off, or whose caller leaves, we have to count ourselves.
type meter struct {
	model          *config.Model
	questionTokens int // as we estimate them
	answerBytes    int
	told           *chat.Usage // by the provider
	said           said        // for the trace
}

// watch looks at a piece that goes by. If the provider ends without a count, ours takes its place, so that the caller sees
// the same numbers as the ledger.
func (meter *meter) watch(chunk *chat.Chunk) {
	for _, choice := range chunk.Choices {
		if choice.Index == 0 { // a trace shows the first one, if the caller asked for several
			meter.said.add(choice.Delta)
			if choice.FinishReason != nil {
				meter.said.finish = *choice.FinishReason
			}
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
	if canBeTrue(chunk.Usage) {
		meter.told = chunk.Usage
		return
	}
	counted, _ := meter.used()
	chunk.Usage = &counted
}

// canBeTrue says whether to believe what a provider counted. With a number below zero, a broken or dishonest one would
// give a team its budget back. With an absurd one, it would use up all of it.
func canBeTrue(told *chat.Usage) bool {
	return told.PromptTokens > 0 && told.PromptTokens <= mostTokens && // no question has 0 tokens
		told.CompletionTokens >= 0 && told.CompletionTokens <= mostTokens
}

func (meter *meter) used() (usage chat.Usage, isEstimated bool) {
	if meter.told != nil {
		return *meter.told, false
	}
	usage.PromptTokens = meter.questionTokens
	usage.CompletionTokens = tokensOf(meter.answerBytes)
	usage.TotalTokens = usage.PromptTokens + usage.CompletionTokens
	return usage, true
}
