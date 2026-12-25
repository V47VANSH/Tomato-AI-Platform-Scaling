// Package anthropic translates between Anthropic's Messages format and the shapes in internal/chat, in both directions:
// some callers speak it, such as Claude Code, and some providers do.
//
// It knows no network. The format is described at https://platform.claude.com/docs/en/api/messages.
package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
)

// question is the body of POST /v1/messages. Fields that no other provider has are not named: they stay in the original.
type question struct {
	Model         string         `json:"model"`
	MaxTokens     *int           `json:"max_tokens,omitzero"`
	System        jsontext.Value `json:"system,omitzero"` // a text or a list of blocks
	Messages      []turn         `json:"messages"`
	Tools         []tool         `json:"tools,omitempty"`
	ToolChoice    *toolChoice    `json:"tool_choice,omitzero"`
	StopSequences []string       `json:"stop_sequences,omitempty"`
	OutputConfig  *outputConfig  `json:"output_config,omitzero"`
	Temperature   *float64       `json:"temperature,omitzero"`
	TopP          *float64       `json:"top_p,omitzero"`
	Stream        bool           `json:"stream,omitzero"`
}

type turn struct {
	Role    string         `json:"role"`
	Content jsontext.Value `json:"content"` // a text or a list of blocks
}

// block is a part of a message. Which fields it has depends on its type.
type block struct {
	Type string `json:"type"`

	Text *string `json:"text,omitzero"` // text

	Source *source `json:"source,omitzero"` // image, document
	Title  string  `json:"title,omitzero"`

	ID    string         `json:"id,omitzero"` // tool_use: the model wants to call a tool
	Name  string         `json:"name,omitzero"`
	Input jsontext.Value `json:"input,omitzero"`

	ToolUseID string         `json:"tool_use_id,omitzero"` // tool_result: what the tool answered
	Content   jsontext.Value `json:"content,omitzero"`     // a text or a list of blocks
	IsError   bool           `json:"is_error,omitzero"`

	CacheControl jsontext.Value `json:"cache_control,omitzero"` // the provider may remember everything up to here
}

// source is where a picture or a document is.
type source struct {
	Type      string `json:"type"` // base64, text or url
	MediaType string `json:"media_type,omitzero"`
	Data      string `json:"data,omitzero"`
	URL       string `json:"url,omitzero"`
}

type tool struct {
	Type         string         `json:"type,omitzero"` // empty or "custom": the caller runs it. Others run at Anthropic
	Name         string         `json:"name"`
	Description  string         `json:"description,omitzero"`
	InputSchema  jsontext.Value `json:"input_schema,omitzero"`
	Strict       *bool          `json:"strict,omitzero"`
	CacheControl jsontext.Value `json:"cache_control,omitzero"`
}

type toolChoice struct {
	Type           string `json:"type"` // auto, any, tool or none
	Name           string `json:"name,omitzero"`
	OnlyOneAtATime bool   `json:"disable_parallel_tool_use,omitzero"`
}

type outputConfig struct {
	Effort string        `json:"effort,omitzero"`
	Format *outputFormat `json:"format,omitzero"`
}

type outputFormat struct {
	Type   string         `json:"type"` // json_schema
	Schema jsontext.Value `json:"schema"`
}

// usage counts tokens. InputTokens are only those that did not come from the provider's cache and were not put there.
// A pointer, because an event names only the counts that have changed.
type usage struct {
	InputTokens      *int `json:"input_tokens,omitzero"`
	CacheWriteTokens *int `json:"cache_creation_input_tokens,omitzero"`
	CacheReadTokens  *int `json:"cache_read_input_tokens,omitzero"`
	OutputTokens     *int `json:"output_tokens,omitzero"`
}

// The types of blocks that both directions know.
const (
	textBlock    = "text"
	toolUseBlock = "tool_use"
	toolResult   = "tool_result"
)

// readBlocks understands both ways to write a content: a text, or a list of blocks.
func readBlocks(content jsontext.Value) ([]block, error) {
	if content.Kind() == '"' {
		var text string
		if err := json.Unmarshal(content, &text); err != nil {
			return nil, err
		}
		return []block{{Type: textBlock, Text: &text}}, nil
	}
	var blocks []block
	if len(content) == 0 {
		return nil, nil
	}
	err := json.Unmarshal(content, &blocks)
	return blocks, err
}

// write turns a value into JSON. All values here were read from JSON or are plain texts, so it can only fail for letters
// that are not UTF-8, and those are replaced.
func write(value any) jsontext.Value {
	text, _ := json.Marshal(value, jsontext.AllowInvalidUTF8(true), json.Deterministic(true))
	return text
}
