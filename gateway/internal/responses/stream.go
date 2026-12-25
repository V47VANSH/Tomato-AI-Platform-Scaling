package responses

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// Event is one event of a streamed answer.
type Event struct {
	Type string
	Data jsontext.Value
}

// openItem is the item that the model is writing. The zero value means: none.
type openItem struct {
	kind   string
	id     string
	callID string // of a call
	name   string // of the tool that is called
	text   strings.Builder
}

// describe returns the item as it is now.
func (item *openItem) describe(status string) fields {
	described := fields{"id": item.id, "type": item.kind, "status": status}
	switch item.kind {
	case messageItem:
		described["role"], described["content"] = "assistant", []fields{}
	case reasoningItem:
		described["summary"], described["content"] = []fields{}, []fields{}
	case callItem:
		described["call_id"], described["name"], described["arguments"] = item.callID, item.name, item.text.String()
		return described
	case customCallItem:
		described["call_id"], described["name"], described["input"] = item.callID, item.name, item.customInput()
		return described
	}
	if status == "completed" {
		described["content"] = []fields{item.part()}
	}
	return described
}

// part is the only part of a message or a thought.
func (item *openItem) part() fields {
	if item.kind == reasoningItem {
		return fields{"type": "reasoning_text", "text": item.text.String()}
	}
	return fields{"type": "output_text", "text": item.text.String(), "annotations": []any{}, "logprobs": []any{}}
}

// customInput takes the text out of the arguments of our translation. If the model did not keep to it, the caller sees what it
// wrote.
func (item *openItem) customInput() string {
	arguments := item.text.String()
	var told customInput
	if json.Unmarshal([]byte(arguments), &told) != nil {
		return arguments
	}
	return told.Input
}

// Write returns the events for the next piece.
func (answer *Answer) Write(piece chat.Chunk) []Event {
	var events []Event
	if answer.createdAt.IsZero() {
		answer.createdAt = time.Now()
		events = append(events,
			answer.event("response.created", fields{"response": answer.describe("in_progress", nil)}),
			answer.event("response.in_progress", fields{"response": answer.describe("in_progress", nil)}))
	}
	for _, choice := range piece.Choices {
		if choice.Index == 0 { // the format has one answer only
			events = append(events, answer.writeChoice(choice)...)
		}
	}
	if piece.Usage != nil {
		events = append(events, answer.endItem()...)
		status := answer.endStatus()
		events = append(events, answer.event("response."+status, fields{"response": answer.describe(status, piece.Usage)}))
	}
	return events
}

// Fail returns the last event of an answer that broke off.
func (answer *Answer) Fail(problem *chat.Error) Event {
	described := answer.describe("failed", nil)
	described["error"] = fields{"code": "server_error", "message": problem.Message}
	return answer.event("response.failed", fields{"response": described})
}

func (answer *Answer) event(kind string, content fields) Event {
	content["type"], content["sequence_number"] = kind, answer.number
	answer.number++
	return Event{kind, write(content)}
}

func (answer *Answer) writeChoice(choice chat.ChunkChoice) []Event {
	var events []Event
	delta := choice.Delta
	if delta.Reasoning != "" {
		events = append(events, answer.addText(reasoningItem, "response.reasoning_text.delta", delta.Reasoning)...)
	}
	if delta.Content != nil && *delta.Content != "" {
		events = append(events, answer.addText(messageItem, "response.output_text.delta", *delta.Content)...)
	}
	for _, call := range delta.ToolCalls {
		events = append(events, answer.addCall(call)...)
	}
	if choice.FinishReason != nil {
		answer.reason = *choice.FinishReason
	}
	return events
}

func (answer *Answer) addText(kind, event, text string) []Event {
	var events []Event
	if answer.open.kind != kind {
		events = answer.beginItem(answer.newItem(kind))
		events = append(events, answer.event("response.content_part.added", answer.place(fields{"content_index": 0, "part": answer.open.part()})))
	}
	answer.open.text.WriteString(text)
	added := fields{"content_index": 0, "delta": text}
	if kind == messageItem {
		added["logprobs"] = []any{}
	}
	return append(events, answer.event(event, answer.place(added)))
}

// addCall takes a piece of a tool call. Only the first piece of a call has an id.
func (answer *Answer) addCall(call chat.ToolCall) []Event {
	var events []Event
	isCalling := answer.open.kind == callItem || answer.open.kind == customCallItem
	if !isCalling || (call.ID != "" && call.ID != answer.open.callID) {
		events = answer.beginItem(answer.newCall(call))
	}
	answer.open.text.WriteString(call.Function.Arguments)
	if call.Function.Arguments != "" && answer.open.kind == callItem { // the input of a custom tool is only known at its end
		events = append(events, answer.event("response.function_call_arguments.delta", answer.place(fields{"delta": call.Function.Arguments})))
	}
	return events
}

// place adds which item an event is about.
func (answer *Answer) place(content fields) fields {
	content["item_id"], content["output_index"] = answer.open.id, len(answer.output)
	return content
}

func (answer *Answer) beginItem(item openItem) []Event {
	events := answer.endItem()
	if len(events) > 0 { // the number of the item before is in the id
		item.id = answer.newItem(item.kind).id
	}
	answer.open = item
	return append(events, answer.event("response.output_item.added", fields{"output_index": len(answer.output), "item": answer.open.describe("in_progress")}))
}

func (answer *Answer) endItem() []Event {
	item := &answer.open
	var events []Event
	switch item.kind {
	case "":
		return nil
	case messageItem:
		events = append(events,
			answer.event("response.output_text.done", answer.place(fields{"content_index": 0, "text": item.text.String(), "logprobs": []any{}})),
			answer.event("response.content_part.done", answer.place(fields{"content_index": 0, "part": item.part()})))
	case reasoningItem:
		events = append(events,
			answer.event("response.reasoning_text.done", answer.place(fields{"content_index": 0, "text": item.text.String()})),
			answer.event("response.content_part.done", answer.place(fields{"content_index": 0, "part": item.part()})))
	case callItem:
		events = append(events,
			answer.event("response.function_call_arguments.done", answer.place(fields{"name": item.name, "arguments": item.text.String()})))
	case customCallItem:
		input := item.customInput()
		events = append(events,
			answer.event("response.custom_tool_call_input.delta", answer.place(fields{"delta": input})),
			answer.event("response.custom_tool_call_input.done", answer.place(fields{"input": input})))
	}
	finished := item.describe("completed")
	events = append(events, answer.event("response.output_item.done", fields{"output_index": len(answer.output), "item": finished}))
	answer.output = append(answer.output, finished)
	answer.open = openItem{}
	return events
}
