package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// A provider speaks Anthropic's format. This file writes a question for it.

// usualLongest is how long an answer may be if the caller did not say. Anthropic demands a number, and what the model thinks
// counts too.
const usualLongest = 16_000

// WriteQuestion writes the body of a request for a streamed answer. If the caller speaks the format, the original leaves
// as it came. Only the name of the model is the provider's.
//
// An error means that this question cannot be asked in this format. Its text is for the caller.
func WriteQuestion(request chat.Request) (jsontext.Value, error) {
	if request.Original != nil {
		return rewrite(request.Original.Body, request.Model, new(true))
	}
	asked, err := translate(request)
	if err != nil {
		return nil, err
	}
	return write(asked), nil
}

// WriteCount writes the body of a request that only counts.
func WriteCount(request chat.Request) (jsontext.Value, error) {
	if request.Original != nil {
		return rewrite(request.Original.Body, request.Model, nil)
	}
	asked, err := translate(request)
	if err != nil {
		return nil, err
	}
	asked.MaxTokens, asked.Stream = nil, false
	return write(asked), nil
}

func rewrite(body jsontext.Value, model string, stream *bool) (jsontext.Value, error) {
	var asked struct {
		Model   string         `json:"model"`
		Stream  *bool          `json:"stream,omitzero"`
		Unknown jsontext.Value `json:",embed"`
	}
	if err := json.Unmarshal(body, &asked); err != nil {
		return nil, errors.New("the body is not valid JSON")
	}
	asked.Model, asked.Stream = model, stream
	return write(asked), nil
}

// translate leaves out what the format does not have, such as "seed", and also "temperature" and "top_p": the newest models
// refuse them, and the newest version of the format has them for no model.
func translate(request chat.Request) (question, error) {
	var other struct {
		settings
		StopTexts   jsontext.Value `json:"stop"` // one text or a list
		HowMany     int            `json:"n"`
		HardThought string         `json:"reasoning_effort"`
		Choice      jsontext.Value `json:"tool_choice"`
	}
	if len(request.Unknown) > 0 {
		if err := json.Unmarshal(request.Unknown, &other); err != nil {
			return question{}, errors.New("one of its settings has the wrong type")
		}
	}
	if other.HowMany > 1 {
		return question{}, errors.New(`it gives one answer, so "n" must be 1`)
	}

	asked := question{Model: request.Model, MaxTokens: longestAnswer(request), Stream: true, StopSequences: readStop(other.StopTexts)}
	var err error
	if asked.System, asked.Messages, err = writeTurns(request); err != nil {
		return question{}, err
	}
	if asked.Tools, err = writeTools(request.Tools); err != nil {
		return question{}, err
	}
	if len(asked.Tools) > 0 {
		asked.ToolChoice = writeChoice(other.Choice, other.ParallelCalls)
	}
	asked.OutputConfig, err = writeOutputConfig(request, other.HardThought)
	return asked, err
}

func longestAnswer(request chat.Request) *int {
	switch {
	case request.MaxCompletionTokens != nil:
		return request.MaxCompletionTokens
	case request.MaxTokens != nil:
		return request.MaxTokens
	}
	return new(usualLongest)
}

func readStop(value jsontext.Value) []string {
	var one string
	if json.Unmarshal(value, &one) == nil && one != "" {
		return []string{one}
	}
	var several []string
	_ = json.Unmarshal(value, &several) // null, or nothing at all
	return several
}

const onlyJSON = "Answer with one JSON object and nothing else."

// writeTurns separates what the system says from the conversation, and joins messages of the same side: all answers of tools
// must come in one message.
func writeTurns(request chat.Request) (system jsontext.Value, turns []turn, err error) {
	var instructions, blocks []block
	role := ""
	finishTurn := func() {
		if len(blocks) > 0 {
			turns = append(turns, turn{Role: role, Content: write(blocks)})
		}
		blocks = nil
	}
	for position, message := range request.Messages {
		written, err := writeMessage(message)
		if err != nil {
			return nil, nil, fmt.Errorf("messages[%d]: %w", position, err)
		}
		switch message.Role {
		case "system", "developer":
			instructions = append(instructions, written...)
			continue
		}
		side := "user" // also "tool"
		if message.Role == "assistant" {
			side = "assistant"
		}
		if side != role {
			finishTurn()
			role = side
		}
		blocks = append(blocks, written...)
	}
	finishTurn()

	if format := request.ResponseFormat; format != nil && format.Type == "json_object" {
		instructions = append(instructions, block{Type: textBlock, Text: new(onlyJSON)}) // the format has no such setting
	}
	if len(instructions) > 0 {
		system = write(instructions)
	}
	return system, turns, nil
}

func writeMessage(message chat.Message) ([]block, error) {
	content, err := writeContent(message.Content)
	if err != nil {
		return nil, err
	}
	var other struct {
		ToolCallID string          `json:"tool_call_id"`
		ToolCalls  []chat.ToolCall `json:"tool_calls"`
	}
	if len(message.Unknown) > 0 && json.Unmarshal(message.Unknown, &other) != nil {
		return nil, errors.New("its tool calls cannot be read")
	}
	if message.Role == "tool" {
		return []block{{Type: toolResult, ToolUseID: other.ToolCallID, Content: write(content)}}, nil
	}
	for _, call := range other.ToolCalls {
		input := jsontext.Value(call.Function.Arguments)
		if strings.TrimSpace(call.Function.Arguments) == "" {
			input = jsontext.Value("{}")
		}
		if !input.IsValid() {
			return nil, fmt.Errorf("the arguments of the call %q are not valid JSON", call.Function.Name)
		}
		content = append(content, block{Type: toolUseBlock, ID: call.ID, Name: call.Function.Name, Input: input})
	}
	return content, nil
}

func writeContent(content jsontext.Value) ([]block, error) {
	blocks := []block{} // not nil, which would be written as null
	switch content.Kind() {
	case '"':
		var text string
		if err := json.Unmarshal(content, &text); err != nil {
			return nil, errors.New("its text cannot be read")
		}
		if text != "" { // Anthropic refuses an empty text
			blocks = append(blocks, block{Type: textBlock, Text: &text})
		}
	case '[':
		var parts []contentPart
		if json.Unmarshal(content, &parts) != nil {
			return nil, errors.New("its parts cannot be read")
		}
		for _, part := range parts {
			written, err := writePart(part)
			if err != nil {
				return nil, err
			}
			if written.Text == nil || *written.Text != "" {
				blocks = append(blocks, written)
			}
		}
	}
	return blocks, nil
}

func writePart(part contentPart) (block, error) {
	written := block{CacheControl: part.CacheControl}
	switch {
	case part.Type == textBlock:
		written.Type, written.Text = textBlock, &part.Text
	case part.Type == "image_url" && part.ImageURL != nil:
		written.Type, written.Source = "image", readDataURL(part.ImageURL.URL)
	case part.Type == "file" && part.File != nil && part.File.Data != "":
		written.Type, written.Title, written.Source = "document", part.File.Name, readDataURL(part.File.Data)
	default:
		return block{}, fmt.Errorf("it cannot read a part of the type %q", part.Type)
	}
	return written, nil
}

// readDataURL takes "data:image/png;base64,iVBORw0…" apart. Any other address stays an address.
func readDataURL(address string) *source {
	head, data, _ := strings.Cut(address, ",")
	mediaType, isData := strings.CutPrefix(strings.TrimSuffix(head, ";base64"), "data:")
	if !isData {
		return &source{Type: "url", URL: address}
	}
	return &source{Type: "base64", MediaType: mediaType, Data: data}
}

func writeTools(offered []jsontext.Value) ([]tool, error) {
	var tools []tool
	for position, value := range offered {
		var known functionTool
		if json.Unmarshal(value, &known) != nil || known.Function.Name == "" {
			return nil, fmt.Errorf("tools[%d] is not a function", position)
		}
		schema := known.Function.Parameters
		if len(schema) == 0 {
			schema = jsontext.Value(`{"type":"object"}`) // a function without arguments
		}
		tools = append(tools, tool{Name: known.Function.Name, Description: known.Function.Description, InputSchema: schema, Strict: known.Function.Strict})
	}
	return tools, nil
}

func writeChoice(wanted jsontext.Value, parallel *bool) *toolChoice {
	choice := toolChoice{Type: "auto", OnlyOneAtATime: parallel != nil && !*parallel}
	var named functionTool
	switch {
	case string(wanted) == `"none"`:
		return &toolChoice{Type: "none"}
	case string(wanted) == `"required"`:
		choice.Type = "any"
	case json.Unmarshal(wanted, &named) == nil && named.Function.Name != "":
		choice.Type, choice.Name = "tool", named.Function.Name
	}
	return &choice
}

// efforts are the words of this format. OpenAI's "minimal" is the lowest one here, and "none" does not exist.
var efforts = []string{"low", "medium", "high", "xhigh", "max"}

func writeOutputConfig(request chat.Request, effort string) (*outputConfig, error) {
	if effort == "minimal" {
		effort = "low"
	}
	config := outputConfig{}
	if slices.Contains(efforts, effort) {
		config.Effort = effort
	}
	if request.NeedsJSONSchema() {
		var format struct {
			JSONSchema struct {
				Schema jsontext.Value `json:"schema"`
			} `json:"json_schema"`
		}
		if json.Unmarshal(request.ResponseFormat.Unknown, &format) != nil || len(format.JSONSchema.Schema) == 0 {
			return nil, errors.New("the JSON schema cannot be read")
		}
		config.Format = &outputFormat{Type: "json_schema", Schema: format.JSONSchema.Schema}
	}
	if config == (outputConfig{}) {
		return nil, nil
	}
	return &config, nil
}
