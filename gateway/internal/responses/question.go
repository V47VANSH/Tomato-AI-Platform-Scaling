package responses

import (
	"cmp"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Asked is what the answer has to repeat of the question, and what is needed to write it.
type Asked struct {
	question    question
	tools       []tool          // those that the model was told about
	customTools map[string]bool // by name
}

// ReadQuestion reads the body of POST /v1/responses.
func ReadQuestion(body []byte) (chat.Request, Asked, *chat.Error) {
	var asked question
	if err := json.Unmarshal(body, &asked); err != nil {
		return chat.Request{}, Asked{}, chat.Unreadable(err)
	}
	if problem := asked.check(); problem != nil {
		return chat.Request{}, Asked{}, problem
	}

	request := chat.Request{Model: asked.Model, Stream: asked.Stream, MaxCompletionTokens: asked.MaxTokens, Temperature: asked.Temperature}
	if asked.Instructions != "" {
		request.Messages = []chat.Message{{Role: "system", Content: write(asked.Instructions)}}
	}
	messages, problem := readInput(asked.Input)
	if problem != nil {
		return chat.Request{}, Asked{}, problem
	}
	request.Messages = append(request.Messages, messages...)

	remembered := Asked{question: asked, customTools: map[string]bool{}}
	for _, offered := range asked.Tools {
		switch offered.Type {
		case customTool:
			remembered.customTools[offered.Name] = true
		case functionTool:
		default: // It runs at OpenAI, so no provider of ours has it. The answer lists the tools that were offered
			continue
		}
		remembered.tools = append(remembered.tools, offered)
		request.Tools = append(request.Tools, writeTool(offered))
	}
	if request.ResponseFormat, problem = readFormat(asked.Text); problem != nil {
		return chat.Request{}, Asked{}, problem
	}
	if request.Unknown, problem = readSettings(asked, len(request.Tools) > 0); problem != nil {
		return chat.Request{}, Asked{}, problem
	}
	return request, remembered, nil
}

func (asked question) check() *chat.Error {
	if asked.Model == "" {
		return chat.InvalidRequest("model", `"model" is missing. Send the name of a model or route, or "auto".`)
	}
	stored := map[string]jsontext.Value{
		"previous_response_id": asked.PreviousID, "conversation": asked.Conversation, "prompt": asked.Prompt,
	}
	for _, field := range []string{"previous_response_id", "conversation", "prompt"} {
		if value := stored[field]; len(value) > 0 && value.Kind() != 'n' {
			return chat.InvalidRequest(field, fmt.Sprintf("%q is not available, because the gateway stores no answers. Send the whole conversation in \"input\".", field))
		}
	}
	if asked.Background {
		return chat.InvalidRequest("background", `"background" is not available, because the gateway stores no answers.`)
	}
	if warmth := asked.Temperature; warmth != nil && (*warmth < 0 || *warmth > 2) {
		return chat.InvalidRequest("temperature", `"temperature" must be between 0 and 2.`)
	}
	if limit := asked.MaxTokens; limit != nil && *limit < 1 {
		return chat.InvalidRequest("max_output_tokens", `"max_output_tokens" must be at least 1.`)
	}
	return nil
}

// conversation grows item by item. OpenAI's older format has fewer and larger pieces: what a model says and all tools that
// it calls are one message, and only a user can show a picture.
type conversation struct {
	messages []chat.Message
	calls    []chat.ToolCall // of the last message, if the model has written it
	pictures []contentPart   // from tools. They follow when all tools have answered
}

func readInput(input jsontext.Value) ([]chat.Message, *chat.Error) {
	if input.Kind() == '"' {
		return []chat.Message{{Role: "user", Content: input}}, nil
	}
	var items []item
	if len(input) == 0 || json.Unmarshal(input, &items) != nil || len(items) == 0 {
		return nil, chat.InvalidRequest("input", `"input" must be a text or a list of items.`)
	}
	var conversation conversation
	for position, item := range items {
		if problem := conversation.add(item, fmt.Sprintf("input[%d]", position)); problem != nil {
			return nil, problem
		}
	}
	conversation.showPictures()
	return conversation.messages, nil
}

func (conversation *conversation) add(item item, place string) *chat.Error {
	switch cmp.Or(item.Type, messageItem) {
	case messageItem:
		return conversation.addMessage(item, place)
	case callItem:
		conversation.addCall(item.CallID, item.Name, item.Arguments)
	case customCallItem:
		conversation.addCall(item.CallID, item.Name, string(write(customInput{item.Input})))
	case "function_call_output", "custom_tool_call_output":
		return conversation.addResult(item, place)
	case reasoningItem:
		// Only the model that had this thought could read it again.
	case "item_reference":
		return chat.InvalidRequest(place, "The gateway stores no items. Send the whole item.")
	default:
		return chat.InvalidRequest(place+".type", "The gateway does not know items of this type.")
	}
	return nil
}

func (conversation *conversation) addMessage(item item, place string) *chat.Error {
	parts, isReadable := readParts(item.Content)
	if !isReadable {
		return chat.InvalidRequest(place+".content", fmt.Sprintf("%q must be a text or a list of parts.", place+".content"))
	}
	role := item.Role
	switch role {
	case "user", "assistant", "system":
	case "developer":
		role = "system" // the older name, which every provider knows
	default:
		return chat.InvalidRequest(place+".role", fmt.Sprintf("%q must be user, assistant, system or developer.", place+".role"))
	}
	conversation.showPictures()
	conversation.calls = nil
	conversation.messages = append(conversation.messages, chat.Message{Role: role, Content: writeParts(parts)})
	return nil
}

func (conversation *conversation) addCall(id, name, arguments string) {
	last := len(conversation.messages) - 1
	if last < 0 || conversation.messages[last].Role != "assistant" {
		conversation.showPictures()
		conversation.messages = append(conversation.messages, chat.Message{Role: "assistant"})
		conversation.calls = nil
		last = len(conversation.messages) - 1
	}
	function := chat.CalledFunction{Name: name, Arguments: arguments}
	conversation.calls = append(conversation.calls, chat.ToolCall{ID: id, Type: "function", Function: function})
	conversation.messages[last].Unknown = write(struct {
		Calls []chat.ToolCall `json:"tool_calls"`
	}{conversation.calls})
}

func (conversation *conversation) addResult(item item, place string) *chat.Error {
	parts, isReadable := readParts(item.Output)
	if !isReadable {
		return chat.InvalidRequest(place+".output", fmt.Sprintf("%q must be a text or a list of parts.", place+".output"))
	}
	var texts []contentPart
	for _, part := range parts {
		if part.Type == "text" {
			texts = append(texts, part)
		} else {
			conversation.pictures = append(conversation.pictures, part)
		}
	}
	answered := write(struct {
		ID string `json:"tool_call_id"`
	}{item.CallID})
	conversation.messages = append(conversation.messages, chat.Message{Role: "tool", Content: writeParts(texts), Unknown: answered})
	return nil
}

func (conversation *conversation) showPictures() {
	if len(conversation.pictures) > 0 {
		conversation.messages = append(conversation.messages, chat.Message{Role: "user", Content: writeParts(conversation.pictures)})
		conversation.pictures = nil
	}
}

// contentPart is a part of a message in OpenAI's older format.
type contentPart struct {
	Type     string    `json:"type"`
	Text     string    `json:"text,omitzero"`
	ImageURL *imageURL `json:"image_url,omitzero"`
	File     *file     `json:"file,omitzero"`
}

type imageURL struct {
	URL    string `json:"url"`
	Detail string `json:"detail,omitzero"`
}

type file struct {
	Name string `json:"filename,omitzero"`
	Data string `json:"file_data"`
}

func readParts(content jsontext.Value) (parts []contentPart, isReadable bool) {
	if content.Kind() == '"' {
		var text string
		err := json.Unmarshal(content, &text)
		return []contentPart{{Type: "text", Text: text}}, err == nil
	}
	var told []part
	if len(content) == 0 || json.Unmarshal(content, &told) != nil {
		return nil, false
	}
	for _, part := range told {
		parts = append(parts, readPart(part))
	}
	return parts, true
}

func readPart(part part) contentPart {
	switch {
	case part.Text != nil:
		return contentPart{Type: "text", Text: *part.Text}
	case part.Refusal != nil:
		return contentPart{Type: "text", Text: *part.Refusal}
	case part.ImageURL != "":
		return contentPart{Type: "image_url", ImageURL: &imageURL{URL: part.ImageURL, Detail: part.Detail}}
	case part.FileData != "":
		return contentPart{Type: "file", File: &file{Name: part.FileName, Data: part.FileData}}
	}
	// The model should know that something is missing, or it answers as if the caller had sent nothing.
	return contentPart{Type: "text", Text: "[A part of this message was left out, because it is stored at OpenAI or this model cannot read it]"}
}

// writeParts writes texts alone as one text, because not every provider accepts a list.
func writeParts(parts []contentPart) jsontext.Value {
	var texts []string
	for _, part := range parts {
		if part.Type != "text" {
			return write(parts)
		}
		texts = append(texts, part.Text)
	}
	return write(strings.Join(texts, "\n\n"))
}

// customInput is what a custom tool gets in our translation: a function with one text.
type customInput struct {
	Input string `json:"input"`
}

var customParameters = jsontext.Value(`{"type":"object","properties":{"input":{"type":"string"}},"required":["input"],"additionalProperties":false}`)

func writeTool(offered tool) jsontext.Value {
	description, parameters := offered.Description, offered.Parameters
	if offered.Type == customTool {
		parameters = customParameters
		if offered.Format != nil && offered.Format.Definition != "" {
			description += "\n\nThe input must follow this grammar:\n" + offered.Format.Definition
		}
	}
	function := map[string]any{"name": offered.Name, "description": description}
	if len(parameters) > 0 && parameters.Kind() != 'n' {
		function["parameters"] = parameters
	}
	if offered.Strict != nil {
		function["strict"] = *offered.Strict
	}
	return write(map[string]any{"type": functionTool, "function": function})
}

func readFormat(style *textStyle) (*chat.ResponseFormat, *chat.Error) {
	if style == nil || len(style.Format) == 0 {
		return nil, nil
	}
	var format textFormat
	if json.Unmarshal(style.Format, &format) != nil {
		return nil, chat.InvalidRequest("text.format", `"text.format" has the wrong type.`)
	}
	switch format.Type {
	case "json_object":
		return &chat.ResponseFormat{Type: format.Type}, nil
	case "json_schema":
		format.Type = "" // the older format has the same fields, one level deeper and without the type
		return &chat.ResponseFormat{Type: "json_schema", Unknown: write(map[string]any{"json_schema": format})}, nil
	}
	return nil, nil
}

// settings are the fields of the older format that the gateway itself does not look at.
type settings struct {
	TopP          *float64 `json:"top_p,omitzero"`
	Effort        string   `json:"reasoning_effort,omitzero"`
	ToolChoice    any      `json:"tool_choice,omitempty"`
	ParallelCalls *bool    `json:"parallel_tool_calls,omitzero"`
}

func readSettings(asked question, hasTools bool) (jsontext.Value, *chat.Error) {
	wanted := settings{TopP: asked.TopP}
	if asked.Reasoning != nil {
		wanted.Effort = asked.Reasoning.Effort
	}
	if !hasTools {
		return write(wanted), nil
	}
	if asked.ParallelCalls != nil && !*asked.ParallelCalls { // "true" is usual, and some providers refuse the field
		wanted.ParallelCalls = asked.ParallelCalls
	}
	choice, problem := readToolChoice(asked.ToolChoice)
	wanted.ToolChoice = choice
	return write(wanted), problem
}

// readToolChoice returns nil if the caller has no wish.
func readToolChoice(choice jsontext.Value) (any, *chat.Error) {
	switch choice.Kind() {
	case '"':
		return choice, nil // auto, none and required are called the same
	case '{':
		var one struct {
			Type string `json:"type"`
			Name string `json:"name"`
		}
		if json.Unmarshal(choice, &one) == nil && (one.Type == functionTool || one.Type == customTool) {
			return map[string]any{"type": functionTool, "function": map[string]string{"name": one.Name}}, nil
		}
		return nil, chat.InvalidRequest("tool_choice", `"tool_choice" can be auto, none, required, or one function of yours.`)
	}
	return nil, nil
}
