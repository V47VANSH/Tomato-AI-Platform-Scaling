package chat

import (
	"encoding/json/v2"
	"errors"
	"fmt"
	"strings"
)

const highestTemperature = 2

// check finds the mistakes that we can explain better than a provider. The rules are those of
// contracts/gateway.openapi.yaml. Everything else is the provider's to judge.
func (request Request) check() *Error {
	if request.Model == "" {
		return InvalidRequest("model", `"model" is missing. Send the name of a model or route, or "auto".`)
	}
	hasPrompt := request.Tomato != nil && request.Tomato.Prompt != nil
	if hasPrompt && request.Tomato.Prompt.Name == "" {
		return InvalidRequest("tomato.prompt.name", `"tomato.prompt.name" is missing.`)
	}
	if len(request.Messages) == 0 && !hasPrompt {
		return InvalidRequest("messages", `"messages" must hold at least one message.`)
	}
	for position, message := range request.Messages {
		if message.Role == "" {
			field := fmt.Sprintf("messages[%d].role", position)
			return InvalidRequest(field, fmt.Sprintf("%q is missing.", field))
		}
	}
	if warmth := request.Temperature; warmth != nil && (*warmth < 0 || *warmth > highestTemperature) {
		return InvalidRequest("temperature", fmt.Sprintf(`"temperature" must be between 0 and %d.`, highestTemperature))
	}
	if limit := request.MaxTokens; limit != nil && *limit < 1 {
		return InvalidRequest("max_tokens", `"max_tokens" must be at least 1.`)
	}
	if limit := request.MaxCompletionTokens; limit != nil && *limit < 1 {
		return InvalidRequest("max_completion_tokens", `"max_completion_tokens" must be at least 1.`)
	}
	return nil
}

// Unreadable says where the JSON is wrong. It never repeats the caller's text, because an error may be logged.
func Unreadable(err error) *Error {
	// errors.AsType looks for an error of this type inside err, like "except SemanticError as wrongType" in Python.
	if wrongType, ok := errors.AsType[*json.SemanticError](err); ok && wrongType.JSONPointer != "" {
		field := readableField(string(wrongType.JSONPointer))
		return InvalidRequest(field, fmt.Sprintf("%q has the wrong type.", field))
	}
	return InvalidRequest("", "The body is not valid JSON.")
}

// readableField turns /messages/0/role into messages[0].role, which is how OpenAI names a field.
func readableField(pointer string) string {
	field := ""
	for part := range strings.SplitSeq(strings.TrimPrefix(pointer, "/"), "/") {
		switch {
		case isNumber(part):
			field += "[" + part + "]"
		case field == "":
			field = part
		default:
			field += "." + part
		}
	}
	return field
}

func isNumber(text string) bool {
	return text != "" && strings.Trim(text, "0123456789") == ""
}
