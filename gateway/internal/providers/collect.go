package providers

import (
	"io"
	"maps"
	"slices"

	"tomato-ai-platform/gateway/internal/anthropic"
	"tomato-ai-platform/gateway/internal/chat"
)

// Collect reads a stream to its end and puts the pieces together into one whole answer.
//
// Every provider is asked for a stream, also when the caller wants the answer in one piece. Only a stream shows early
// that a provider is alive (docs/decisions/0029).
func Collect(stream Stream) (chat.Completion, error) {
	answer := chat.Completion{Object: "chat.completion"}
	choices := map[int]*collectedChoice{}
	var original anthropic.Whole // stays empty unless the caller speaks the provider's format
	for {
		chunk, err := stream.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			return chat.Completion{}, err
		}
		answer.ID, answer.Created, answer.Model = chunk.ID, chunk.Created, chunk.Model
		answer.Unknown = mergeFields(answer.Unknown, chunk.Unknown)
		if chunk.Usage != nil {
			answer.Usage = *chunk.Usage
		}
		if chunk.Original != nil {
			original.Add(*chunk.Original)
		}
		for _, piece := range chunk.Choices {
			if choices[piece.Index] == nil {
				choices[piece.Index] = &collectedChoice{}
			}
			choices[piece.Index].add(piece)
		}
	}

	for _, index := range slices.Sorted(maps.Keys(choices)) {
		answer.Choices = append(answer.Choices, choices[index].finish(index))
	}
	answer.Original = original.Message()
	return answer, nil
}

// collectedChoice is one answer while it grows.
type collectedChoice struct {
	choice  chat.Choice
	content []byte // appending to bytes is fast; adding to a text would copy all of it for every word
	thought []byte
	calls   []*collectedCall
}

type collectedCall struct {
	number    int
	call      chat.ToolCall
	arguments []byte
}

func (collected *collectedChoice) add(piece chat.ChunkChoice) {
	message := &collected.choice.Message
	collected.choice.Unknown = mergeFields(collected.choice.Unknown, piece.Unknown)
	message.Unknown = mergeFields(message.Unknown, piece.Delta.Unknown)

	if piece.Delta.Content != nil {
		collected.content = append(collected.content, *piece.Delta.Content...)
	}
	collected.thought = append(collected.thought, piece.Delta.Reasoning...)
	for _, call := range piece.Delta.ToolCalls {
		collected.addCall(call)
	}
	if piece.FinishReason != nil {
		collected.choice.FinishReason = *piece.FinishReason
	}
}

func (collected *collectedChoice) addCall(piece chat.ToolCall) {
	call := collected.findCall(*piece.Index) // never nil here: the stream numbers every call
	if piece.ID != "" {
		call.call.ID = piece.ID
	}
	if piece.Type != "" {
		call.call.Type = piece.Type
	}
	call.call.Function.Name += piece.Function.Name
	call.arguments = append(call.arguments, piece.Function.Arguments...)
	call.call.Unknown = mergeFields(call.call.Unknown, piece.Unknown)
	call.call.Function.Unknown = mergeFields(call.call.Function.Unknown, piece.Function.Unknown)
}

// findCall looks for the call with this number and begins it if it is new.
func (collected *collectedChoice) findCall(number int) *collectedCall {
	for _, call := range collected.calls {
		if call.number == number {
			return call
		}
	}
	call := &collectedCall{number: number}
	call.call.Type = "function" // the only type there is, and some providers leave it out
	collected.calls = append(collected.calls, call)
	return call
}

func (collected *collectedChoice) finish(index int) chat.Choice {
	choice := collected.choice
	choice.Index = index
	choice.Message.Role = "assistant"
	choice.Message.Reasoning = string(collected.thought)
	for _, call := range collected.calls {
		call.call.Function.Arguments = string(call.arguments)
		choice.Message.ToolCalls = append(choice.Message.ToolCalls, call.call)
	}
	// In OpenAI's form, "calls a tool and says nothing" has no content at all. Otherwise there is always a text.
	if len(collected.content) > 0 || len(collected.calls) == 0 {
		text := string(collected.content)
		choice.Message.Content = &text
	}
	return choice
}
