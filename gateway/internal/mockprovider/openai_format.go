package mockprovider

import "encoding/json"

// This file holds the shapes of the OpenAI chat format, like Pydantic models. The text after each field, such as
// `json:"model"`, is its name in JSON.
//
// The mock provider has its own copy of these shapes on purpose. If it shared them with the gateway, a mistake in them
// would be made on both sides and no test could notice it.

// chatRequest holds the parts of a request that change what the mock provider does. Other fields are allowed and ignored.
type chatRequest struct {
	Model    string           `json:"model"`
	Messages []requestMessage `json:"messages"`

	// Stream asks for the answer piece by piece.
	Stream        bool          `json:"stream"`
	StreamOptions streamOptions `json:"stream_options"`

	// Tools are the functions the model may ask the caller to run.
	Tools []offeredTool `json:"tools"`
}

type offeredTool struct {
	Function struct {
		Name string `json:"name"`
	} `json:"function"`
}

type streamOptions struct {
	// IncludeUsage asks for the token count in one more chunk at the end.
	IncludeUsage bool `json:"include_usage"`
}

type requestMessage struct {
	Role string `json:"role"`

	// Content is either a text or a list of parts, so it stays unread JSON until text() looks at it.
	Content json.RawMessage `json:"content"`
}

// contentPart is one element of a message such as [{"type": "text", "text": "Hello"}, {"type": "image_url", ...}].
type contentPart struct {
	Text string `json:"text"`
}

// text returns what the message says. Parts that are not text, such as images, count as nothing.
//
// "(message requestMessage)" before the name makes this a method of requestMessage, like self in Python.
func (message requestMessage) text() string {
	var wholeText string
	if json.Unmarshal(message.Content, &wholeText) == nil {
		return wholeText
	}

	var parts []contentPart
	if json.Unmarshal(message.Content, &parts) != nil {
		return ""
	}
	joined := ""
	for _, part := range parts {
		joined += part.Text + " "
	}
	return joined
}

// chatCompletion is a whole answer, sent in one piece.
type chatCompletion struct {
	ID      string             `json:"id"`
	Object  string             `json:"object"`
	Created int64              `json:"created"` // seconds since 1970
	Model   string             `json:"model"`
	Choices []completionChoice `json:"choices"`
	Usage   tokenUsage         `json:"usage"`
}

type completionChoice struct {
	Index        int           `json:"index"`
	Message      answerMessage `json:"message"`
	FinishReason string        `json:"finish_reason"`
}

type answerMessage struct {
	Role      string     `json:"role"`
	Content   *string    `json:"content"` // null when the model calls a tool instead of speaking
	ToolCalls []toolCall `json:"tool_calls,omitempty"`
}

// toolCall is the model asking the caller to run a function.
type toolCall struct {
	ID       string         `json:"id"`
	Type     string         `json:"type"`
	Function calledFunction `json:"function"`
}

type calledFunction struct {
	Name      string `json:"name"`
	Arguments string `json:"arguments"` // JSON inside a text, which is how OpenAI defined it
}

// chatChunk is one piece of a streamed answer.
type chatChunk struct {
	ID      string        `json:"id"`
	Object  string        `json:"object"`
	Created int64         `json:"created"`
	Model   string        `json:"model"`
	Choices []chunkChoice `json:"choices"`
	Usage   *tokenUsage   `json:"usage,omitempty"` // omitempty leaves the field out when there is nothing in it
}

type chunkChoice struct {
	Index        int          `json:"index"`
	Delta        messagePiece `json:"delta"`
	FinishReason *string      `json:"finish_reason"` // null until the last piece
}

// messagePiece is what one chunk adds to the message.
type messagePiece struct {
	Role      string          `json:"role,omitempty"` // only in the first piece
	Content   string          `json:"content,omitempty"`
	ToolCalls []toolCallPiece `json:"tool_calls,omitempty"`
}

// toolCallPiece adds to one tool call. Index says which one, because a real model may make several at once.
type toolCallPiece struct {
	Index    int           `json:"index"`
	ID       string        `json:"id,omitempty"`   // only in the first piece
	Type     string        `json:"type,omitempty"` // only in the first piece
	Function functionPiece `json:"function"`
}

type functionPiece struct {
	Name      string `json:"name,omitempty"` // only in the first piece
	Arguments string `json:"arguments"`
}

type tokenUsage struct {
	PromptTokens     int `json:"prompt_tokens"`
	CompletionTokens int `json:"completion_tokens"`
	TotalTokens      int `json:"total_tokens"`
}

// errorAnswer is the shape of every error, so that the official SDKs raise the right exception.
type errorAnswer struct {
	Error errorDetails `json:"error"`
}

type errorDetails struct {
	Message string  `json:"message"`
	Type    string  `json:"type"`
	Param   *string `json:"param"` // always null here. A pointer can be nil, which becomes null in JSON
	Code    string  `json:"code"`
}
