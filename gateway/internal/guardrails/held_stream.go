package guardrails

import (
	"io"

	"tomato-ai-platform/gateway/internal/chat"
)

// Stream is an answer that arrives in pieces. It is the same as providers.Stream; a package names what it needs itself.
type Stream interface {
	Next() (chat.Chunk, error)
	Close()
}

// heldStream passes an answer on while it arrives, and holds the end of a text back as long as nobody can say what becomes of
// it. Two things need that: putting personal data back, and checking what a model says.
type heldStream struct {
	stream   Stream
	decider  decider
	heldBack map[channel]string
	last     chat.Chunk
	hasEnded bool
}

// decider says what goes on. An error from it ends the answer.
type decider interface {
	// take gets what was held back together with the new piece behind it.
	take(where channel, text string) (ready, waits string, err error)

	// finish gets what still waits when the text is over.
	finish(where channel, text string) (string, error)
}

func hold(stream Stream, decider decider) Stream {
	return &heldStream{stream: stream, decider: decider, heldBack: map[channel]string{}}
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
func (held *heldStream) Next() (chat.Chunk, error) {
	if held.hasEnded {
		return chat.Chunk{}, io.EOF
	}
	chunk, err := held.stream.Next()
	if err == io.EOF {
		held.hasEnded = true
		return held.giveRest()
	}
	if err != nil {
		return chunk, err
	}
	for position := range chunk.Choices {
		choice := &chunk.Choices[position]
		err := held.takeChoice(choice)
		if err == nil && (choice.FinishReason != nil || chunk.Original != nil && chunk.Original.EndsText) {
			err = held.release(choice)
		}
		if err != nil {
			held.hasEnded = true
			return chat.Chunk{}, err
		}
	}
	held.last = chunk
	return chunk, nil
}

// Close is part of the interface Stream.
func (held *heldStream) Close() {
	held.stream.Close()
}

func (held *heldStream) takeChoice(choice *chat.ChunkChoice) error {
	delta := &choice.Delta
	if delta.Content != nil {
		text, err := held.add(channel{choice.Index, content, 0}, *delta.Content)
		if err != nil {
			return err
		}
		delta.Content = &text
	}
	if delta.Reasoning != "" {
		text, err := held.add(channel{choice.Index, reasoning, 0}, delta.Reasoning)
		if err != nil {
			return err
		}
		delta.Reasoning = text
	}
	for position := range delta.ToolCalls {
		call := &delta.ToolCalls[position]
		text, err := held.add(channel{choice.Index, arguments, *call.Index}, call.Function.Arguments) // the adapter numbers every call
		if err != nil {
			return err
		}
		call.Function.Arguments = text
	}
	return nil
}

// add returns what can be sent now, and holds the rest back.
func (held *heldStream) add(where channel, piece string) (string, error) {
	ready, waits, err := held.decider.take(where, held.heldBack[where]+piece)
	delete(held.heldBack, where)
	if waits != "" {
		held.heldBack[where] = waits
	}
	return ready, err
}

// release adds everything that is still held back for a choice, because its text is over.
func (held *heldStream) release(choice *chat.ChunkChoice) error {
	delta := &choice.Delta
	for where, waiting := range held.heldBack {
		if where.choice != choice.Index {
			continue
		}
		text, err := held.decider.finish(where, waiting)
		if err != nil {
			return err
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
		delete(held.heldBack, where)
	}
	return nil
}

// giveRest is for a provider that ends without giving a reason. What is held back must not be lost.
func (held *heldStream) giveRest() (chat.Chunk, error) {
	if len(held.heldBack) == 0 {
		return chat.Chunk{}, io.EOF
	}
	rest := chat.Chunk{ID: held.last.ID, Object: held.last.Object, Created: held.last.Created, Model: held.last.Model}
	choices := map[int]bool{}
	for where := range held.heldBack {
		choices[where.choice] = true
	}
	for index := range choices {
		choice := chat.ChunkChoice{Index: index}
		if err := held.release(&choice); err != nil {
			return chat.Chunk{}, err
		}
		rest.Choices = append(rest.Choices, choice)
	}
	return rest, nil
}
