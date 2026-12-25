package chat

import "encoding/json/jsontext"

// Completion is a whole answer, sent in one piece. Like Request, it keeps the fields that we do not know.
type Completion struct {
	ID      string         `json:"id"`
	Object  string         `json:"object"`
	Created int64          `json:"created"` // seconds since 1970
	Model   string         `json:"model"`
	Choices []Choice       `json:"choices"`
	Usage   Usage          `json:"usage"`
	Unknown jsontext.Value `json:",embed"`

	// Original is the same answer in the format of the caller, if the provider speaks it too. Otherwise it is empty.
	Original jsontext.Value `json:"-"`
}

// Choice is one of several answers to the same question. Nearly always there is only one.
type Choice struct {
	Index        int            `json:"index"`
	Message      AnswerMessage  `json:"message"`
	FinishReason string         `json:"finish_reason"`
	Unknown      jsontext.Value `json:",embed"`
}

// AnswerMessage is what the model said.
type AnswerMessage struct {
	Role      string         `json:"role"`
	Content   *string        `json:"content"`            // null when the model calls a tool instead of speaking
	Reasoning string         `json:"reasoning,omitzero"` // what the model thought first, if it tells
	ToolCalls []ToolCall     `json:"tool_calls,omitempty"`
	Unknown   jsontext.Value `json:",embed"`
}

// ToolCall is the model asking the caller to run a function. In a stream it arrives in pieces, and Index says which
// call a piece belongs to. In a whole answer Index is absent.
type ToolCall struct {
	Index    *int           `json:"index,omitzero"`
	ID       string         `json:"id,omitzero"`   // in a stream, only in the first piece
	Type     string         `json:"type,omitzero"` // same
	Function CalledFunction `json:"function"`
	Unknown  jsontext.Value `json:",embed"`
}

// CalledFunction is the function to run.
type CalledFunction struct {
	Name      string         `json:"name,omitzero"` // in a stream, only in the first piece
	Arguments string         `json:"arguments"`     // JSON inside a text, which is how OpenAI defined it
	Unknown   jsontext.Value `json:",embed"`
}

// Chunk is one piece of a streamed answer.
type Chunk struct {
	ID      string         `json:"id"`
	Object  string         `json:"object"`
	Created int64          `json:"created"`
	Model   string         `json:"model"`
	Choices []ChunkChoice  `json:"choices"`
	Usage   *Usage         `json:"usage,omitzero"` // only in the last chunk, and only if the caller asked for it
	Unknown jsontext.Value `json:",embed"`

	// Original is the event that this piece was made of, if the caller speaks the provider's format. Then a piece can also
	// have nothing else in it: every event is passed on.
	Original *OriginalEvent `json:"-"`
}

// ChunkChoice is what one chunk adds to one of the answers.
type ChunkChoice struct {
	Index        int            `json:"index"`
	Delta        Delta          `json:"delta"`
	FinishReason *string        `json:"finish_reason"` // null until the answer ends
	Unknown      jsontext.Value `json:",embed"`
}

// Delta is what one chunk adds to the message.
type Delta struct {
	Role      string         `json:"role,omitzero"`
	Content   *string        `json:"content,omitzero"`
	Reasoning string         `json:"reasoning,omitzero"`
	ToolCalls []ToolCall     `json:"tool_calls,omitempty"`
	Unknown   jsontext.Value `json:",embed"`
}

// Usage counts tokens. The money is worked out from it.
type Usage struct {
	PromptTokens     int            `json:"prompt_tokens"`
	CompletionTokens int            `json:"completion_tokens"`
	TotalTokens      int            `json:"total_tokens"`
	Unknown          jsontext.Value `json:",embed"`
}

// The reasons for the end of an answer that the gateway has to know.
const (
	FinishedSpeaking  = "stop"
	FinishedWithTools = "tool_calls"
)
