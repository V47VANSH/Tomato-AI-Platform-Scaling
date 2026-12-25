// Package responses translates between OpenAI's Responses format and the shapes of package chat. It is OpenAI's newer way to
// ask, and some programs, such as Codex, know no other.
package responses

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
)

// question is the body of POST /v1/responses. A field that we do not know is ignored.
type question struct {
	Model        string         `json:"model"`
	Input        jsontext.Value `json:"input"` // a text, or a list of items
	Instructions string         `json:"instructions"`
	Stream       bool           `json:"stream"`

	Tools         []tool         `json:"tools"`
	ToolChoice    jsontext.Value `json:"tool_choice"`
	ParallelCalls *bool          `json:"parallel_tool_calls"`

	MaxTokens   *int       `json:"max_output_tokens"`
	Temperature *float64   `json:"temperature"`
	TopP        *float64   `json:"top_p"`
	Reasoning   *reasoning `json:"reasoning"`
	Text        *textStyle `json:"text"`

	// These need a conversation or a prompt that OpenAI has stored. We store none, so we refuse them.
	PreviousID   jsontext.Value `json:"previous_response_id"`
	Conversation jsontext.Value `json:"conversation"`
	Prompt       jsontext.Value `json:"prompt"`
	Background   bool           `json:"background"`
}

type reasoning struct {
	Effort string `json:"effort,omitzero"`
}

type textStyle struct {
	Format jsontext.Value `json:"format"`
}

type textFormat struct {
	Type        string         `json:"type,omitzero"` // text, json_object or json_schema
	Name        string         `json:"name,omitzero"`
	Description string         `json:"description,omitzero"`
	Schema      jsontext.Value `json:"schema,omitzero"`
	Strict      *bool          `json:"strict,omitzero"`
}

// tool is a function, a "custom" tool that takes a text instead of JSON, or one that runs at OpenAI.
type tool struct {
	Type        string         `json:"type"`
	Name        string         `json:"name"`
	Description string         `json:"description"`
	Parameters  jsontext.Value `json:"parameters"`
	Strict      *bool          `json:"strict"`
	Format      *grammar       `json:"format"` // only of a custom tool
}

type grammar struct {
	Type       string `json:"type"`       // text or grammar
	Definition string `json:"definition"` // which texts are allowed
}

// item is one entry of the input. Everything is a list of items here: messages, calls of tools, and their results.
type item struct {
	Type      string         `json:"type"` // empty: a message
	Role      string         `json:"role"`
	Content   jsontext.Value `json:"content"`
	CallID    string         `json:"call_id"`
	Name      string         `json:"name"`
	Arguments string         `json:"arguments"` // JSON inside a text
	Input     string         `json:"input"`     // of a custom tool: any text
	Output    jsontext.Value `json:"output"`    // a text, or a list of parts
}

// part is a piece of a message.
type part struct {
	Type     string  `json:"type"`
	Text     *string `json:"text"`
	Refusal  *string `json:"refusal"`
	ImageURL string  `json:"image_url"`
	Detail   string  `json:"detail"`
	FileName string  `json:"filename"`
	FileData string  `json:"file_data"`
}

// The types of items and tools that both directions know.
const (
	messageItem    = "message"
	callItem       = "function_call"
	customCallItem = "custom_tool_call"
	reasoningItem  = "reasoning"

	functionTool = "function"
	customTool   = "custom"
)

// write turns a value into JSON. All values here were read from JSON or are plain texts, so it can only fail for letters
// that are not UTF-8, and those are replaced.
func write(value any) jsontext.Value {
	text, _ := json.Marshal(value, jsontext.AllowInvalidUTF8(true), json.Deterministic(true))
	return text
}
