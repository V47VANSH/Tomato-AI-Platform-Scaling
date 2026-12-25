package chat

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"time"
)

// Request is what a caller sends to POST /v1/chat/completions.
//
// Only the fields that the gateway looks at are named here. All others land in Unknown and leave the gateway as they
// came, so a provider's new feature works on the day it appears.
type Request struct {
	Model    string    `json:"model"`
	Messages []Message `json:"messages"`

	Stream        bool           `json:"stream,omitzero"`
	StreamOptions *StreamOptions `json:"stream_options,omitzero"`

	// Tools are the functions the model may ask the caller to run. We only need to know that there are some.
	Tools []jsontext.Value `json:"tools,omitempty"`

	// ResponseFormat may demand an answer that follows a JSON schema.
	ResponseFormat *ResponseFormat `json:"response_format,omitzero"`

	// A pointer can be nil, so it keeps "not sent" apart from "sent as 0".
	Temperature         *float64 `json:"temperature,omitzero"`
	MaxTokens           *int     `json:"max_tokens,omitzero"`
	MaxCompletionTokens *int     `json:"max_completion_tokens,omitzero"` // OpenAI's newer name for MaxTokens

	// Tomato is our own extension. A provider must never see it.
	Tomato *Extension `json:"tomato,omitzero"`

	// Task is empty for a chat. For everything else, all fields but the model are in Unknown.
	Task Task `json:"-"`

	// Call is what a web service gets. nil for everything else.
	Call *Call `json:"-"`

	// Original is nil if the caller speaks OpenAI's format.
	Original *Original `json:"-"`

	// What the rules of a route add to one attempt.
	Headers   map[string]string `json:"-"` // sent along to the provider
	FirstWord time.Duration     `json:"-"` // the longest wait for the first word. 0: as usual

	// Unknown holds all other fields, unread. "embed" puts them back at the same level when the request is written.
	Unknown jsontext.Value `json:",embed"`
}

// Message is one turn of the conversation.
type Message struct {
	Role string `json:"role"`

	// Content is a text, a list of parts, or null, so it stays unread JSON.
	Content jsontext.Value `json:"content,omitzero"`

	// Unknown also carries the tool calls of earlier turns, with the signatures that Google wants back.
	Unknown jsontext.Value `json:",embed"`
}

// StreamOptions belongs to a streamed request.
type StreamOptions struct {
	// IncludeUsage asks for the token count in the last chunk.
	IncludeUsage bool           `json:"include_usage,omitzero"`
	Unknown      jsontext.Value `json:",embed"`
}

// ResponseFormat says what the answer must look like.
type ResponseFormat struct {
	Type    string         `json:"type"` // text, json_object or json_schema
	Unknown jsontext.Value `json:",embed"`
}

// Extension is the field "tomato" of a request.
type Extension struct {
	Prompt *PromptWish `json:"prompt,omitzero"`
}

// PromptWish names a saved prompt. Its messages come before those of the request.
type PromptWish struct {
	Name      string            `json:"name"`
	Label     string            `json:"label"`   // empty: "production"
	Version   *int              `json:"version"` // instead of a label
	Variables map[string]string `json:"variables"`
}

// ReadRequest turns the body of a request into a Request, and refuses what no provider could answer.
func ReadRequest(body []byte) (Request, *Error) {
	var request Request
	if err := json.Unmarshal(body, &request); err != nil {
		return Request{}, Unreadable(err)
	}
	if problem := request.check(); problem != nil {
		return Request{}, problem
	}
	return request, nil
}

// WantsUsage says whether a streamed answer must end with the token count.
func (request Request) WantsUsage() bool {
	return request.StreamOptions != nil && request.StreamOptions.IncludeUsage
}

// NeedsJSONSchema says whether the answer must follow a JSON schema. Not every model can do that.
func (request Request) NeedsJSONSchema() bool {
	return request.ResponseFormat != nil && request.ResponseFormat.Type == "json_schema"
}
