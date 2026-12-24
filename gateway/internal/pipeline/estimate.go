package pipeline

import (
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/routing"
)

const (
	// bytesPerToken is the usual rule for English. Hindi needs more bytes for each letter but also more tokens, so it is
	// not far off there either. The order of the models depends on it, what is reserved, and the price of an answer that
	// breaks off before the provider has told its own count.
	bytesPerToken = 4

	// usualAnswer is how long we expect an answer to be if the caller set no limit.
	usualAnswer = 500
)

// estimateNeeds looks at a request the way a strategy has to see it.
func estimateNeeds(request chat.Request) routing.Needs {
	return routing.Needs{
		Tools:        len(request.Tools) > 0,
		JSONSchema:   request.NeedsJSONSchema(),
		InputTokens:  tokensOf(bytesOf(request)),
		OutputTokens: expectedAnswer(request),
	}
}

func bytesOf(request chat.Request) int {
	size := 0
	for _, message := range request.Messages {
		size += len(message.Content) + len(message.Unknown)
	}
	for _, tool := range request.Tools {
		size += len(tool)
	}
	return size
}

// tokensOf rounds up: also one letter is a token.
func tokensOf(bytes int) int {
	return (bytes + bytesPerToken - 1) / bytesPerToken
}

func expectedAnswer(request chat.Request) int {
	switch {
	case request.MaxCompletionTokens != nil:
		return *request.MaxCompletionTokens
	case request.MaxTokens != nil:
		return *request.MaxTokens
	}
	return usualAnswer
}
