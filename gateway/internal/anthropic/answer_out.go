package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"

	"tomato-ai-platform/gateway/internal/chat"
)

// Event is one event for a caller who speaks Anthropic's format.
type Event struct {
	Type string
	Data jsontext.Value
}

// Writer turns the pieces of one answer into events. If the provider speaks the format too, its own events go on as they are.
// Otherwise they are made from the pieces: a message with blocks, one after the other.
type Writer struct {
	// Model is the name that the caller knows, for events that we make.
	Model string

	hasStarted bool
	openBlock  string // empty: none is open
	openCall   int    // the number of the tool call in the open block
	blocks     int    // how many have begun
	reason     string // why the answer ended. The event about it waits for the token count
	isOriginal bool
}

// Write returns the events for the next piece.
func (writer *Writer) Write(piece chat.Chunk) []Event {
	if piece.Original != nil {
		writer.isOriginal = true
		return passOn(piece)
	}
	if writer.isOriginal {
		return nil // the token count, which was in the provider's own events
	}

	var events []Event
	if !writer.hasStarted {
		writer.hasStarted = true
		events = append(events, writer.start(piece))
	}
	for _, choice := range piece.Choices {
		if choice.Index == 0 { // the format has one answer only
			events = append(events, writer.writeChoice(choice)...)
		}
	}
	if piece.Usage != nil {
		events = append(events, writer.finish(*piece.Usage)...)
	}
	return events
}

// passOn sends an event of the provider. Its text is taken from our piece if a guardrail has changed it there.
func passOn(piece chat.Chunk) []Event {
	original := piece.Original
	same := []Event{{original.Type, original.Data}}
	kind, text := addedText(piece)
	switch {
	case original.Type == blockDelta && kind != "" && text != original.Text:
		return []Event{{blockDelta, replaceText(original.Data, kind, text)}}
	case original.EndsText && text != "": // it was held back until now, and must come before the end
		var place struct {
			Index int `json:"index"`
		}
		_ = json.Unmarshal(original.Data, &place)
		return append([]Event{makeEvent(blockDelta, map[string]any{"index": place.Index, "delta": map[string]any{"type": kind, fieldOf[kind]: text}})}, same...)
	}
	return same
}

// fieldOf says in which field a delta has its text.
var fieldOf = map[string]string{textDelta: "text", thinkingDelta: "thinking", inputDelta: "partial_json"}

func addedText(piece chat.Chunk) (kind, text string) {
	if len(piece.Choices) == 0 {
		return "", ""
	}
	delta := piece.Choices[0].Delta
	switch {
	case delta.Content != nil:
		return textDelta, *delta.Content
	case delta.Reasoning != "":
		return thinkingDelta, delta.Reasoning
	case len(delta.ToolCalls) > 0:
		return inputDelta, delta.ToolCalls[0].Function.Arguments
	}
	return "", ""
}

func replaceText(data jsontext.Value, kind, text string) jsontext.Value {
	event := readFields(data)
	delta := readFields(event["delta"])
	delta[fieldOf[kind]] = write(text)
	event["delta"] = write(delta)
	return write(event)
}

func makeEvent(kind string, fields map[string]any) Event {
	fields["type"] = kind
	return Event{kind, write(fields)}
}

func (writer *Writer) start(piece chat.Chunk) Event {
	return makeEvent(messageStart, map[string]any{"message": map[string]any{
		"id": piece.ID, "type": "message", "role": "assistant", "model": writer.Model, "content": []any{},
		"stop_reason": nil, "stop_sequence": nil,
		"usage": map[string]int{"input_tokens": 0, "output_tokens": 0}, // not known yet. The true count comes at the end
	}})
}

func (writer *Writer) writeChoice(choice chat.ChunkChoice) []Event {
	var events []Event
	delta := choice.Delta
	if delta.Reasoning != "" {
		// A thought without Anthropic's signature could not be sent back in the next turn. So the caller only learns that the
		// model is still busy.
		events = append(events, makeEvent(pingEvent, map[string]any{}))
	}
	if delta.Content != nil && *delta.Content != "" {
		if writer.openBlock != textBlock {
			events = append(events, writer.startBlock(textBlock, map[string]any{"type": textBlock, "text": ""})...)
		}
		events = append(events, writer.addToBlock(textDelta, *delta.Content))
	}
	for _, call := range delta.ToolCalls {
		number := 0
		if call.Index != nil {
			number = *call.Index
		}
		if writer.openBlock != toolUseBlock || number != writer.openCall {
			writer.openCall = number
			events = append(events, writer.startBlock(toolUseBlock, map[string]any{
				"type": toolUseBlock, "id": call.ID, "name": call.Function.Name, "input": map[string]any{},
			})...)
		}
		if call.Function.Arguments != "" {
			events = append(events, writer.addToBlock(inputDelta, call.Function.Arguments))
		}
	}
	if choice.FinishReason != nil {
		writer.reason = *choice.FinishReason
	}
	return events
}

func (writer *Writer) startBlock(kind string, block map[string]any) []Event {
	events := writer.endBlock()
	writer.openBlock = kind
	writer.blocks++
	return append(events, makeEvent(blockStart, map[string]any{"index": writer.blocks - 1, "content_block": block}))
}

func (writer *Writer) endBlock() []Event {
	if writer.openBlock == "" {
		return nil
	}
	writer.openBlock = ""
	return []Event{makeEvent(blockStop, map[string]any{"index": writer.blocks - 1})}
}

func (writer *Writer) addToBlock(kind, text string) Event {
	return makeEvent(blockDelta, map[string]any{"index": writer.blocks - 1, "delta": map[string]any{"type": kind, fieldOf[kind]: text}})
}

func (writer *Writer) finish(counted chat.Usage) []Event {
	return append(writer.endBlock(),
		makeEvent(messageDelta, map[string]any{
			"delta": map[string]any{"stop_reason": writeReason(writer.reason), "stop_sequence": nil},
			"usage": writeUsage(counted),
		}),
		makeEvent(messageStop, map[string]any{}))
}

// WriteAnswer returns a whole answer as a message.
func WriteAnswer(answer chat.Completion, model string) jsontext.Value {
	if len(answer.Original) > 0 {
		return answer.Original
	}
	content, reason := []block{}, ""
	if len(answer.Choices) > 0 {
		message := answer.Choices[0].Message
		reason = answer.Choices[0].FinishReason
		if message.Content != nil && *message.Content != "" {
			content = append(content, block{Type: textBlock, Text: message.Content})
		}
		for _, call := range message.ToolCalls {
			content = append(content, block{Type: toolUseBlock, ID: call.ID, Name: call.Function.Name, Input: asObject(call.Function.Arguments)})
		}
	}
	return write(map[string]any{
		"id": answer.ID, "type": "message", "role": "assistant", "model": model, "content": content,
		"stop_reason": writeReason(reason), "stop_sequence": nil, "usage": writeUsage(answer.Usage),
	})
}

// asObject reads the arguments of a call. A model can write something that is no JSON. The caller then sees what it was.
func asObject(arguments string) jsontext.Value {
	if arguments == "" {
		return jsontext.Value("{}")
	}
	if value := jsontext.Value(arguments); value.IsValid() && value.Kind() == '{' {
		return value
	}
	return write(map[string]string{"invalid_arguments": arguments})
}

func writeReason(reason string) string {
	switch reason {
	case chat.FinishedWithTools:
		return "tool_use"
	case finishedByLength:
		return "max_tokens"
	case finishedByFilter:
		return "refusal"
	}
	return "end_turn"
}

func writeUsage(counted chat.Usage) usage {
	var details usageDetails
	_ = json.Unmarshal(counted.Unknown, &details) // most providers have no cache, or do not tell
	fresh := max(0, counted.PromptTokens-details.Prompt.Read-details.Prompt.Written)
	return usage{InputTokens: &fresh, CacheWriteTokens: &details.Prompt.Written, CacheReadTokens: &details.Prompt.Read, OutputTokens: &counted.CompletionTokens}
}
