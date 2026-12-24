package pipeline

import (
	"io"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// replay turns a whole answer into a stream, for a caller who wants both a stream and a JSON schema. An answer can only be
// checked when it is whole, and one that has already left cannot be repaired.
func replay(answer chat.Completion) providers.Stream {
	piece := func() chat.Chunk {
		return chat.Chunk{ID: answer.ID, Object: "chat.completion.chunk", Created: answer.Created, Model: answer.Model, Choices: []chat.ChunkChoice{}}
	}
	var pieces []chat.Chunk
	for _, choice := range answer.Choices {
		message, said, ended := choice.Message, piece(), piece()
		for number := range message.ToolCalls {
			message.ToolCalls[number].Index = &number // a stream numbers its calls
		}
		// Both types have the same fields, so Go can turn one into the other. If a field is ever added to only one of them,
		// this line no longer compiles.
		said.Choices = append(said.Choices, chat.ChunkChoice{Index: choice.Index, Delta: chat.Delta(message)})
		ended.Choices = append(ended.Choices, chat.ChunkChoice{Index: choice.Index, FinishReason: &choice.FinishReason})
		pieces = append(pieces, said, ended)
	}
	count := piece()
	count.Usage = &answer.Usage
	return &replayedStream{pieces: append(pieces, count)}
}

type replayedStream struct {
	pieces []chat.Chunk
}

// Next is part of the interface providers.Stream.
func (stream *replayedStream) Next() (chat.Chunk, error) {
	if len(stream.pieces) == 0 {
		return chat.Chunk{}, io.EOF
	}
	next := stream.pieces[0]
	stream.pieces = stream.pieces[1:]
	return next, nil
}

// Close is part of the interface providers.Stream. The provider was finished long ago.
func (stream *replayedStream) Close() {}
