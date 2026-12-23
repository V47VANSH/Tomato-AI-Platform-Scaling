package pipeline

import (
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/routing"
)

const (
	// bytesPerToken is the usual rule for English. Hindi needs more bytes for each letter but also more tokens, so it is
	// not far off there either. Only the order of the models depends on it, never a refusal or a price.
	bytesPerToken = 4

	// usualAnswer is how long we expect an answer to be if the caller set no limit.
	usualAnswer = 500
)

// estimateNeeds looks at a request the way a strategy has to see it.
func estimateNeeds(request chat.Request) routing.Needs {
	size := 0
	for _, message := range request.Messages {
		size += len(message.Content) + len(message.Unknown)
	}
	for _, tool := range request.Tools {
		size += len(tool)
	}
	return routing.Needs{
		Tools:        len(request.Tools) > 0,
		JSONSchema:   request.NeedsJSONSchema(),
		InputTokens:  size / bytesPerToken,
		OutputTokens: expectedAnswer(request),
	}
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
