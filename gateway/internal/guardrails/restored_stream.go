package guardrails

import (
	"io"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// Stream is an answer that arrives in pieces. It is the same as providers.Stream; a package names what it needs itself.
type Stream interface {
	Next() (chat.Chunk, error)
	Close()
}

// RestoreStream puts the personal data back into an answer while it arrives.
//
// A placeholder can be cut in two: "[PHO" and "NE_1]". So the end of a piece is held back while it could be the beginning
// of a placeholder. Everything else goes on at once.
func RestoreStream(stream Stream, hidden *Hidden) Stream {
	if hidden.IsEmpty() {
		return stream
	}
	return &restoredStream{stream: stream, hidden: hidden, heldBack: map[channel]string{}}
}

type restoredStream struct {
	stream   Stream
	hidden   *Hidden
	heldBack map[channel]string
	last     chat.Chunk
	hasEnded bool
}

// channel is one of the texts that grow at the same time.
type channel struct {
	choice int
	part   part
	call   int // which tool call, if part is arguments
}

type part int

const (
	content part = iota
	reasoning
	arguments
)

// Next is part of the interface Stream.
func (restored *restoredStream) Next() (chat.Chunk, error) {
	if restored.hasEnded {
		return chat.Chunk{}, io.EOF
	}
	chunk, err := restored.stream.Next()
	if err == io.EOF {
		restored.hasEnded = true
		return restored.giveRest()
	}
	if err != nil {
		return chunk, err
	}
	for position := range chunk.Choices {
		restored.restoreChoice(&chunk.Choices[position])
		if chunk.Original != nil && chunk.Original.EndsText {
			restored.release(&chunk.Choices[position])
		}
	}
	restored.last = chunk
	return chunk, nil
}

// Close is part of the interface Stream.
func (restored *restoredStream) Close() {
	restored.stream.Close()
}

func (restored *restoredStream) restoreChoice(choice *chat.ChunkChoice) {
	delta := &choice.Delta
	if delta.Content != nil {
		text := restored.add(channel{choice.Index, content, 0}, *delta.Content)
		delta.Content = &text
	}
	if delta.Reasoning != "" {
		delta.Reasoning = restored.add(channel{choice.Index, reasoning, 0}, delta.Reasoning)
	}
	for position := range delta.ToolCalls {
		call := &delta.ToolCalls[position]
		call.Function.Arguments = restored.add(channel{choice.Index, arguments, *call.Index}, call.Function.Arguments) // the adapter numbers every call
	}
	if choice.FinishReason != nil {
		restored.release(choice)
	}
}

// add returns what can be sent now, and holds the rest back.
func (restored *restoredStream) add(where channel, piece string) string {
	text := restored.heldBack[where] + piece
	delete(restored.heldBack, where)
	if start := strings.LastIndexByte(text, '['); start != -1 && restored.hidden.couldBecomePlaceholder(text[start:]) {
		restored.heldBack[where] = text[start:]
		text = text[:start]
	}
	return restored.hidden.Restore(text)
}

// release adds everything that is still held back for a choice: the answer is over, so it was no placeholder.
func (restored *restoredStream) release(choice *chat.ChunkChoice) {
	delta := &choice.Delta
	for where, text := range restored.heldBack {
		if where.choice != choice.Index {
			continue
		}
		switch where.part {
		case content:
			if delta.Content != nil {
				text = *delta.Content + text
			}
			delta.Content = &text
		case reasoning:
			delta.Reasoning += text
		case arguments:
			call := where.call
			delta.ToolCalls = append(delta.ToolCalls, chat.ToolCall{Index: &call, Function: chat.CalledFunction{Arguments: text}})
		}
		delete(restored.heldBack, where)
	}
}

// giveRest is for a provider that ends without giving a reason. What is held back must not be lost.
func (restored *restoredStream) giveRest() (chat.Chunk, error) {
	if len(restored.heldBack) == 0 {
		return chat.Chunk{}, io.EOF
	}
	rest := chat.Chunk{ID: restored.last.ID, Object: restored.last.Object, Created: restored.last.Created, Model: restored.last.Model}
	choices := map[int]bool{}
	for where := range restored.heldBack {
		choices[where.choice] = true
	}
	for index := range choices {
		choice := chat.ChunkChoice{Index: index}
		restored.release(&choice)
		rest.Choices = append(rest.Choices, choice)
	}
	return rest, nil
}
