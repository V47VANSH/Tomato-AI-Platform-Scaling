package providers

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
)

// This file joins the fields of a stream that we do not know by name, such as Google's thought_signature or the list
// "logprobs". Nobody tells us how, so there are four rules:
//
//   - null adds nothing
//   - two objects are joined field by field
//   - a list is made longer. Items with the same "index" are one item in pieces, and are joined
//   - of anything else, the newest counts. Only the texts named below are written one after the other

// writtenInPieces are fields whose text arrives bit by bit.
var writtenInPieces = map[string]bool{
	"refusal":           true, // OpenAI: why the model does not want to answer
	"reasoning_content": true, // DeepSeek's name for reasoning
	"text":              true, // OpenRouter: {"reasoning_details": [{"index": 0, "text": "The"}]}
	"summary":           true, // same
}

// fields is a JSON object of which only the names are read. The values stay as they came, digit by digit.
type fields map[string]jsontext.Value

// mergeFields joins two objects. Either may be empty.
func mergeFields(old, piece jsontext.Value) jsontext.Value {
	if len(piece) == 0 {
		return old
	}
	if len(old) == 0 {
		return piece.Clone() // the original belongs to the piece, which is forgotten soon
	}
	var oldFields, newFields fields
	if json.Unmarshal(old, &oldFields) != nil || json.Unmarshal(piece, &newFields) != nil {
		return piece.Clone()
	}
	for name, value := range newFields {
		oldFields[name] = mergeValues(name, oldFields[name], value)
	}
	return write(oldFields)
}

func mergeValues(name string, old, piece jsontext.Value) jsontext.Value {
	switch {
	case piece.Kind() == 'n':
		return old // if there was nothing before, it is written as null
	case old.Kind() != piece.Kind(): // also when there was nothing before, or null
		return piece
	case piece.Kind() == '{':
		return mergeFields(old, piece)
	case piece.Kind() == '[':
		return mergeLists(old, piece)
	case piece.Kind() == '"' && writtenInPieces[name]:
		return joinTexts(old, piece)
	}
	return piece
}

func mergeLists(old, piece jsontext.Value) jsontext.Value {
	var oldItems, newItems []jsontext.Value
	if json.Unmarshal(old, &oldItems) != nil || json.Unmarshal(piece, &newItems) != nil {
		return piece
	}
	for _, item := range newItems {
		position := findSameIndex(oldItems, item)
		if position < 0 {
			oldItems = append(oldItems, item)
			continue
		}
		oldItems[position] = mergeFields(oldItems[position], item)
	}
	return write(oldItems)
}

// findSameIndex returns the position of the item that this one continues, or -1.
func findSameIndex(items []jsontext.Value, piece jsontext.Value) int {
	wanted, hasIndex := readIndex(piece)
	if !hasIndex {
		return -1
	}
	for position, item := range items {
		if index, exists := readIndex(item); exists && index == wanted {
			return position
		}
	}
	return -1
}

func readIndex(item jsontext.Value) (index int, exists bool) {
	var numbered struct {
		Index *int `json:"index"`
	}
	if json.Unmarshal(item, &numbered) != nil || numbered.Index == nil {
		return 0, false
	}
	return *numbered.Index, true
}

func joinTexts(old, piece jsontext.Value) jsontext.Value {
	var first, second string
	if json.Unmarshal(old, &first) != nil || json.Unmarshal(piece, &second) != nil {
		return piece
	}
	return write(first + second)
}

// write turns values back into JSON. They were read from JSON a moment ago, so it cannot fail.
func write(value any) jsontext.Value {
	text, _ := json.Marshal(value, json.Deterministic(true)) // fields in a fixed order, so that tests can compare
	return text
}
