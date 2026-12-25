package anthropic

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// The names of the events of a streamed answer. There are more, and new ones may come at any time.
const (
	messageStart = "message_start"
	blockStart   = "content_block_start"
	blockDelta   = "content_block_delta"
	blockStop    = "content_block_stop"
	messageDelta = "message_delta"
	messageStop  = "message_stop"
	errorEvent   = "error"
	pingEvent    = "ping"
)

// The names of what a delta can add.
const (
	textDelta     = "text_delta"
	thinkingDelta = "thinking_delta"
	inputDelta    = "input_json_delta"
)

// event is one event of a streamed answer. Which fields it has depends on its type.
type event struct {
	Type    string `json:"type"`
	Index   int    `json:"index"`
	Message struct {
		ID    string `json:"id"`
		Model string `json:"model"`
		Usage usage  `json:"usage"`
	} `json:"message"`
	Block block `json:"content_block"`
	Delta struct {
		Type        string `json:"type"`
		Text        string `json:"text"`
		Thinking    string `json:"thinking"`
		PartialJSON string `json:"partial_json"`
		StopReason  string `json:"stop_reason"`
	} `json:"delta"`
	Usage usage         `json:"usage"`
	Error ProviderError `json:"error"`
}

// ProviderError is an error that arrives in the middle of an answer.
type ProviderError struct {
	Type    string `json:"type"` // such as overloaded_error
	Message string `json:"message"`
}

// Error makes *ProviderError an error.
func (problem *ProviderError) Error() string {
	return problem.Type + ": " + problem.Message
}

var errNotAnEvent = errors.New("this is not an event of a streamed answer")

// Reader turns the events of one streamed answer into pieces in our shape.
type Reader struct {
	// KeepsOriginals is for a caller who speaks the format too. Every event then becomes a piece, with the event in it.
	KeepsOriginals bool

	// HasBegun is true once the model has begun to speak, to think or to act. An error can still come before that.
	HasBegun bool

	// IsFinished is true after the last event.
	IsFinished bool

	id, model string
	created   int64
	usage     usage

	calls       int    // how many tool calls have begun
	openBlock   string // the type of the block that is being written
	hasArgument bool   // the open tool call has said something
}

// Read reads one event. isUseful is false if it has nothing in it for the caller.
func (reader *Reader) Read(data []byte) (piece chat.Chunk, isUseful bool, err error) {
	var event event
	if json.Unmarshal(data, &event) != nil || event.Type == "" {
		return chat.Chunk{}, false, errNotAnEvent
	}
	if event.Type == errorEvent {
		return chat.Chunk{}, false, &event.Error
	}

	choice, isUseful := reader.follow(event)
	piece = reader.piece()
	if isUseful {
		piece.Choices = append(piece.Choices, choice)
	}
	if !reader.KeepsOriginals {
		return piece, isUseful, nil
	}
	piece.Original = &chat.OriginalEvent{
		Type: event.Type, Data: jsontext.Value(data).Clone(), Text: event.Delta.Text + event.Delta.Thinking + event.Delta.PartialJSON,
	}
	if event.Type == blockStop {
		piece.Original.EndsText = true
		piece.Choices = []chat.ChunkChoice{{}} // room for the end of a text that somebody held back
	}
	return piece, true, nil
}

// Usage is the last piece. Everything the model read counts, also what came from the provider's cache.
func (reader *Reader) Usage() chat.Chunk {
	counted := reader.usage
	fresh, written, read, answered := valueOf(counted.InputTokens), valueOf(counted.CacheWriteTokens), valueOf(counted.CacheReadTokens), valueOf(counted.OutputTokens)
	total := chat.Usage{PromptTokens: fresh + written + read, CompletionTokens: answered}
	total.TotalTokens = total.PromptTokens + total.CompletionTokens
	if written+read > 0 {
		total.Unknown = write(usageDetails{cacheDetails{Read: read, Written: written}})
	}
	last := reader.piece()
	last.Usage = &total
	return last
}

// usageDetails is how OpenAI's format tells what came from the provider's cache.
type usageDetails struct {
	Prompt cacheDetails `json:"prompt_tokens_details"`
}

type cacheDetails struct {
	Read    int `json:"cached_tokens"`
	Written int `json:"cache_write_tokens"`
}

func (reader *Reader) piece() chat.Chunk {
	return chat.Chunk{ID: reader.id, Object: "chat.completion.chunk", Created: reader.created, Model: reader.model, Choices: []chat.ChunkChoice{}}
}

// follow remembers what an event says, and returns what a caller of OpenAI's format has to know of it.
func (reader *Reader) follow(event event) (choice chat.ChunkChoice, isUseful bool) {
	delta := &choice.Delta
	switch event.Type {
	case messageStart:
		reader.id, reader.model, reader.created = event.Message.ID, event.Message.Model, time.Now().Unix()
		reader.usage.update(event.Message.Usage)
		delta.Role = "assistant"
		return choice, true

	case blockStart:
		reader.HasBegun = true
		reader.openBlock, reader.hasArgument = event.Block.Type, false
		if event.Block.Type != toolUseBlock {
			return choice, false
		}
		number := reader.calls
		reader.calls++
		delta.ToolCalls = []chat.ToolCall{{Index: &number, ID: event.Block.ID, Type: "function", Function: chat.CalledFunction{Name: event.Block.Name}}}
		return choice, true

	case blockDelta:
		return reader.followDelta(event)

	case blockStop:
		// A function without arguments gets an empty text here, and in OpenAI's format an empty object.
		if reader.openBlock == toolUseBlock && !reader.hasArgument && !reader.KeepsOriginals {
			delta.ToolCalls = reader.addArguments("{}")
			return choice, true
		}

	case messageDelta:
		reader.HasBegun = true
		reader.usage.update(event.Usage)
		if event.Delta.StopReason != "" {
			reason := readReason(event.Delta.StopReason)
			choice.FinishReason = &reason
			return choice, true
		}

	case messageStop:
		reader.IsFinished = true
	}
	return choice, false
}

func (reader *Reader) followDelta(event event) (choice chat.ChunkChoice, isUseful bool) {
	switch event.Delta.Type {
	case textDelta:
		choice.Delta.Content = &event.Delta.Text
		return choice, true
	case thinkingDelta:
		choice.Delta.Reasoning = event.Delta.Thinking
		return choice, event.Delta.Thinking != ""
	case inputDelta:
		// Tools that run at Anthropic have an input too. The caller has nothing to do for them.
		if reader.openBlock != toolUseBlock || event.Delta.PartialJSON == "" {
			return choice, false
		}
		reader.hasArgument = true
		choice.Delta.ToolCalls = reader.addArguments(event.Delta.PartialJSON)
		return choice, true
	}
	return choice, false
}

func (reader *Reader) addArguments(text string) []chat.ToolCall {
	number := reader.calls - 1
	return []chat.ToolCall{{Index: &number, Function: chat.CalledFunction{Arguments: text}}}
}

// update takes over the counts that an event names. Each is the sum so far, and not what was added.
func (counted *usage) update(newer usage) {
	for _, count := range []struct{ old, new **int }{
		{&counted.InputTokens, &newer.InputTokens},
		{&counted.CacheWriteTokens, &newer.CacheWriteTokens},
		{&counted.CacheReadTokens, &newer.CacheReadTokens},
		{&counted.OutputTokens, &newer.OutputTokens},
	} {
		if *count.new != nil {
			*count.old = *count.new
		}
	}
}

func valueOf(count *int) int {
	if count == nil {
		return 0
	}
	return *count
}

// readReason translates why an answer ended.
func readReason(reason string) string {
	switch reason {
	case "tool_use":
		return chat.FinishedWithTools
	case "max_tokens", "model_context_window_exceeded":
		return finishedByLength
	case "refusal":
		return finishedByFilter
	}
	return chat.FinishedSpeaking
}

const (
	finishedByLength = "length"
	finishedByFilter = "content_filter"
)
