package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"maps"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Whole puts the events of a streamed answer together into the message that a caller gets who did not ask for a stream.
//
// It works with the names of the fields and not with fixed shapes, so that a new kind of block arrives completely.
type Whole struct {
	message fields
	blocks  []*growingBlock
}

type fields map[string]jsontext.Value

type growingBlock struct {
	fields    fields
	texts     map[string]*strings.Builder // by the name of the field that grows, such as "thinking"
	input     strings.Builder             // JSON in pieces
	citations []jsontext.Value
}

// Add takes the next event.
func (whole *Whole) Add(event chat.OriginalEvent) {
	var told fields
	if json.Unmarshal(event.Data, &told) != nil {
		return // the Reader has read it already, so this cannot happen
	}
	switch event.Type {
	case messageStart:
		whole.message = readFields(told["message"])
	case blockStart:
		whole.blocks = append(whole.blocks, &growingBlock{fields: readFields(told["content_block"]), texts: map[string]*strings.Builder{}})
	case blockDelta:
		if len(whole.blocks) > 0 { // blocks come one after the other
			whole.blocks[len(whole.blocks)-1].add(readFields(told["delta"]))
		}
	case messageDelta:
		whole.finish(told)
	}
}

// finish takes over what is only known at the end: the reason, the count, and whatever else stands there.
func (whole *Whole) finish(told fields) {
	if whole.message == nil {
		whole.message = fields{}
	}
	maps.Copy(whole.message, readFields(told["delta"]))
	counts := readFields(whole.message["usage"])
	maps.Copy(counts, readFields(told["usage"]))
	delete(told, "type")
	delete(told, "delta")
	maps.Copy(whole.message, told)
	whole.message["usage"] = write(counts)
}

func (block *growingBlock) add(delta fields) {
	var kind string
	_ = json.Unmarshal(delta["type"], &kind)
	delete(delta, "type")
	switch kind {
	case inputDelta:
		block.input.WriteString(readText(delta["partial_json"]))
	case "citations_delta":
		block.citations = append(block.citations, delta["citation"])
	default: // a text that grows: "text", "thinking", "signature"
		for name, value := range delta {
			if value.Kind() != '"' {
				block.fields[name] = value
				continue
			}
			if block.texts[name] == nil {
				block.texts[name] = &strings.Builder{}
				block.texts[name].WriteString(readText(block.fields[name]))
			}
			block.texts[name].WriteString(readText(value))
		}
	}
}

func (block *growingBlock) finish() fields {
	for name, text := range block.texts {
		block.fields[name] = write(text.String())
	}
	if input := jsontext.Value(block.input.String()); len(input) > 0 && input.IsValid() {
		block.fields["input"] = input
	}
	if len(block.citations) > 0 {
		block.fields["citations"] = write(block.citations)
	}
	return block.fields
}

// Message returns the whole message, or nothing if there were no events.
func (whole *Whole) Message() jsontext.Value {
	if whole.message == nil {
		return nil
	}
	content := []fields{}
	for _, block := range whole.blocks {
		content = append(content, block.finish())
	}
	whole.message["content"] = write(content)
	return write(whole.message)
}

func readFields(value jsontext.Value) fields {
	read := fields{}
	_ = json.Unmarshal(value, &read) // what is no object has no fields
	if read == nil {                 // null
		return fields{}
	}
	return read
}

func readText(value jsontext.Value) string {
	var text string
	_ = json.Unmarshal(value, &text)
	return text
}
