package tasks

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"

	"tomato-ai-platform/gateway/internal/chat"
)

var errIncomplete = errors.New("the answer does not have a result for each text")

// counts is how providers tell what a question cost. Some know only the sum.
type counts struct {
	Prompt int `json:"prompt_tokens"`
	Total  int `json:"total_tokens"`
}

// ReadAnswer reads what a provider said. The answer itself stays JSON, in Original. The text beside it is for the trace.
func ReadAnswer(request chat.Request, body []byte) (chat.Completion, error) {
	var told fields
	if err := json.Unmarshal(body, &told); err != nil {
		return chat.Completion{}, err
	}
	summary := ""
	switch request.Task {
	case chat.Embedding:
		found, asked := len(listOf(told["data"])), len(textsOf(readFields(request.Unknown)["input"]))
		if found != asked {
			return chat.Completion{}, errIncomplete
		}
		summary = fmt.Sprintf("Embeddings: %d", found)
	case chat.Rerank:
		if results := listOf(told["data"]); len(told["results"]) == 0 && len(results) > 0 { // Voyage's name for it
			told["results"] = told["data"]
			delete(told, "data")
		}
		results := listOf(told["results"])
		if len(results) == 0 {
			return chat.Completion{}, errIncomplete
		}
		if limit, isSet := readLimit(readFields(request.Unknown)); isSet && limit < len(results) {
			told["results"] = write(results[:limit]) // the best ones come first
		}
		summary = string(told["results"])
	case chat.Moderation:
		if len(listOf(told["results"])) == 0 {
			return chat.Completion{}, errIncomplete
		}
		summary = string(told["results"])
	}

	var counted counts
	if usage := told["usage"]; len(usage) > 0 {
		_ = json.Unmarshal(usage, &counted) // without it, we count ourselves
	}
	tokens := max(counted.Prompt, counted.Total)
	return chat.Completion{
		Original: write(told), Usage: chat.Usage{PromptTokens: tokens, TotalTokens: tokens},
		Choices: []chat.Choice{{Message: chat.AnswerMessage{Role: "assistant", Content: &summary}, FinishReason: chat.FinishedSpeaking}},
	}, nil
}

// WriteAnswer returns the answer for the caller, with the name that they know and the count that they pay for.
func WriteAnswer(task chat.Task, answer chat.Completion, model string) jsontext.Value {
	told := readFields(answer.Original)
	told["model"] = write(model)
	if task != chat.Moderation { // OpenAI's format has no count there
		usage := readFields(told["usage"])
		usage["prompt_tokens"], usage["total_tokens"] = write(answer.Usage.PromptTokens), write(answer.Usage.TotalTokens)
		told["usage"] = write(usage)
	}
	return write(told)
}
