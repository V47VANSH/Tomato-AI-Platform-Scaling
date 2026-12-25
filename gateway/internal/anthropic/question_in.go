package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// A caller speaks Anthropic's format. This file says the same in our shapes, for the guardrails, the limits, the trace and
// every provider that does not speak it.
//
// What only Claude knows is left out here: thoughts, tools that run at Anthropic, how hard to think. It stays in the
// original, which goes to a provider that speaks the format.

// ReadQuestion reads the body of POST /v1/messages.
func ReadQuestion(body []byte, headers map[string]string) (chat.Request, *chat.Error) {
	request, asked, problem := read(body, headers)
	if problem != nil {
		return chat.Request{}, problem
	}
	if asked.MaxTokens == nil {
		return chat.Request{}, chat.InvalidRequest("max_tokens", "max_tokens: Field required")
	}
	return request, nil
}

// ReadCount reads the body of POST /v1/messages/count_tokens, which asks for no answer and so has no "max_tokens".
func ReadCount(body []byte, headers map[string]string) (chat.Request, *chat.Error) {
	request, _, problem := read(body, headers)
	return request, problem
}

func read(body []byte, headers map[string]string) (chat.Request, question, *chat.Error) {
	var asked question
	if err := json.Unmarshal(body, &asked); err != nil {
		return chat.Request{}, asked, chat.Unreadable(err)
	}
	if asked.Model == "" {
		return chat.Request{}, asked, chat.InvalidRequest("model", "model: Field required")
	}
	if len(asked.Messages) == 0 {
		return chat.Request{}, asked, chat.InvalidRequest("messages", "messages: at least one message is required")
	}

	request := chat.Request{
		Model: asked.Model, Stream: asked.Stream, MaxCompletionTokens: asked.MaxTokens, Temperature: asked.Temperature,
		Original: &chat.Original{Body: body, Headers: headers},
	}
	system, err := readSystem(asked.System)
	if err != nil {
		return chat.Request{}, asked, chat.InvalidRequest("system", "system: must be a text or a list of text blocks")
	}
	request.Messages = system
	for position, turn := range asked.Messages {
		messages, err := readTurn(turn)
		if err != nil {
			return chat.Request{}, asked, chat.InvalidRequest("messages", fmt.Sprintf("messages.%d.content: must be a text or a list of blocks", position))
		}
		request.Messages = append(request.Messages, messages...)
	}
	for _, offered := range asked.Tools {
		if offered.Type == "" || offered.Type == "custom" {
			request.Tools = append(request.Tools, readTool(offered))
		}
	}
	request.ResponseFormat = readFormat(asked.OutputConfig)
	request.Unknown = readSettings(asked, len(request.Tools) > 0)
	return request, asked, nil
}

func readSystem(content jsontext.Value) ([]chat.Message, error) {
	blocks, err := readBlocks(content)
	blocks = slices.DeleteFunc(blocks, isBillingNote)
	if err != nil || len(blocks) == 0 {
		return nil, err
	}
	return []chat.Message{{Role: "system", Content: write(joinTexts(blocks))}}, nil
}

// isBillingNote recognises a line that Claude Code writes for Anthropic's billing. Anthropic takes it out before the model
// reads the rest. Any other model would take it for an instruction.
func isBillingNote(block block) bool {
	return block.Text != nil && strings.HasPrefix(*block.Text, "x-anthropic-billing-header:")
}

// readTurn returns more than one message if tools have answered: OpenAI's format has a message for each of them.
func readTurn(turn turn) ([]chat.Message, error) {
	blocks, err := readBlocks(turn.Content)
	if err != nil {
		return nil, err
	}
	switch turn.Role {
	case "assistant":
		return []chat.Message{readAnswerOfModel(blocks)}, nil
	case "system":
		return []chat.Message{{Role: "system", Content: write(joinTexts(blocks))}}, nil
	}

	var results []chat.Message
	var parts []contentPart
	for _, block := range blocks {
		if block.Type != toolResult {
			parts = append(parts, readPart(block))
			continue
		}
		answer, pictures, err := readToolResult(block)
		if err != nil {
			return nil, err
		}
		results = append(results, answer)
		parts = append(parts, pictures...)
	}
	if len(parts) == 0 && len(results) > 0 {
		return results, nil
	}
	return append(results, chat.Message{Role: turn.Role, Content: writeParts(parts)}), nil
}

// contentPart is a part of a message in OpenAI's format.
type contentPart struct {
	Type     string    `json:"type"`
	Text     string    `json:"text,omitzero"`
	ImageURL *imageURL `json:"image_url,omitzero"`
	File     *file     `json:"file,omitzero"`

	CacheControl jsontext.Value `json:"cache_control,omitzero"` // not OpenAI's. Several gateways accept it for Claude
}

type imageURL struct {
	URL string `json:"url"`
}

type file struct {
	Name string `json:"filename,omitzero"`
	Data string `json:"file_data,omitzero"` // data:application/pdf;base64,…
}

func textPart(text string) contentPart {
	return contentPart{Type: textBlock, Text: text}
}

// leftOut takes the place of something that cannot be translated. The model should know that something is missing, or it
// answers as if the caller had sent nothing.
func leftOut(what string) contentPart {
	return textPart(fmt.Sprintf("[%s was left out, because this model cannot read it]", what))
}

func readPart(block block) contentPart {
	switch {
	case block.Text != nil:
		return textPart(*block.Text)
	case block.Source == nil:
		return leftOut("A block of the type " + block.Type)
	case block.Source.Type == "text":
		return textPart(block.Source.Data)
	case block.Type == "image" && block.Source.Type == "url":
		return contentPart{Type: "image_url", ImageURL: &imageURL{URL: block.Source.URL}}
	case block.Type == "image" && block.Source.Type == "base64":
		return contentPart{Type: "image_url", ImageURL: &imageURL{URL: asDataURL(*block.Source)}}
	case block.Type == "document" && block.Source.Type == "base64":
		return contentPart{Type: "file", File: &file{Name: block.Title, Data: asDataURL(*block.Source)}}
	}
	return leftOut("A block of the type " + block.Type)
}

func asDataURL(source source) string {
	return "data:" + source.MediaType + ";base64," + source.Data
}

// writeParts writes texts alone as one text, because not every provider accepts a list.
func writeParts(parts []contentPart) jsontext.Value {
	parts = slices.DeleteFunc(parts, func(part contentPart) bool { return part.Type == textBlock && part.Text == "" })
	var texts []string
	for _, part := range parts {
		if part.Type != textBlock {
			return write(parts)
		}
		texts = append(texts, part.Text)
	}
	return write(strings.Join(texts, "\n\n"))
}

func joinTexts(blocks []block) string {
	var texts []string
	for _, block := range blocks {
		if block.Text != nil {
			texts = append(texts, *block.Text)
		}
	}
	return strings.Join(texts, "\n\n")
}

// readToolResult returns the text of a tool's answer as a message, and its pictures by themselves: in OpenAI's format only a
// user can send a picture.
func readToolResult(result block) (chat.Message, []contentPart, error) {
	blocks, err := readBlocks(result.Content)
	if err != nil {
		return chat.Message{}, nil, err
	}
	var texts []string
	var pictures []contentPart
	for _, block := range blocks {
		if part := readPart(block); part.Type == textBlock {
			texts = append(texts, part.Text)
		} else {
			pictures = append(pictures, part)
		}
	}
	text := strings.Join(texts, "\n\n")
	if result.IsError {
		text = "Error: " + text
	}
	answered := write(struct {
		ID string `json:"tool_call_id"`
	}{result.ToolUseID})
	return chat.Message{Role: "tool", Content: write(text), Unknown: answered}, pictures, nil
}

func readAnswerOfModel(blocks []block) chat.Message {
	message := chat.Message{Role: "assistant"}
	var calls []chat.ToolCall
	for _, block := range blocks {
		if block.Type == toolUseBlock {
			function := chat.CalledFunction{Name: block.Name, Arguments: string(block.Input)}
			calls = append(calls, chat.ToolCall{ID: block.ID, Type: "function", Function: function})
		}
	}
	if text := joinTexts(blocks); text != "" || len(calls) == 0 {
		message.Content = write(text)
	}
	if len(calls) > 0 {
		message.Unknown = write(struct {
			Calls []chat.ToolCall `json:"tool_calls"`
		}{calls})
	}
	return message
}

// function is a tool in OpenAI's format.
type function struct {
	Name        string         `json:"name"`
	Description string         `json:"description,omitzero"`
	Parameters  jsontext.Value `json:"parameters,omitzero"`
	Strict      *bool          `json:"strict,omitzero"`
}

type functionTool struct {
	Type     string   `json:"type"` // always "function"
	Function function `json:"function"`
}

func readTool(offered tool) jsontext.Value {
	return write(functionTool{Type: "function", Function: function{
		Name: offered.Name, Description: offered.Description, Parameters: offered.InputSchema, Strict: offered.Strict,
	}})
}

func readFormat(config *outputConfig) *chat.ResponseFormat {
	if config == nil || config.Format == nil || config.Format.Type != "json_schema" {
		return nil
	}
	return &chat.ResponseFormat{Type: "json_schema", Unknown: write(map[string]any{
		"json_schema": map[string]any{"name": "answer", "schema": config.Format.Schema, "strict": true},
	})}
}

// settings are the fields of OpenAI's format that the gateway itself does not look at.
type settings struct {
	Stop          []string `json:"stop,omitempty"`
	TopP          *float64 `json:"top_p,omitzero"`
	ToolChoice    any      `json:"tool_choice,omitempty"`
	ParallelCalls *bool    `json:"parallel_tool_calls,omitzero"`
}

func readSettings(asked question, hasTools bool) jsontext.Value {
	wanted := settings{Stop: asked.StopSequences, TopP: asked.TopP}
	if choice := asked.ToolChoice; choice != nil && hasTools {
		switch choice.Type {
		case "any":
			wanted.ToolChoice = "required"
		case "tool":
			wanted.ToolChoice = functionTool{Type: "function", Function: function{Name: choice.Name}}
		default: // auto and none are called the same
			wanted.ToolChoice = choice.Type
		}
		if choice.OnlyOneAtATime {
			wanted.ParallelCalls = new(false)
		}
	}
	return write(wanted)
}
