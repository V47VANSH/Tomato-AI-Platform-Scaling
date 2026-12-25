package providers

import (
	"encoding/json/v2"
	"io"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
)

// openAIStream reads one streamed answer in OpenAI's format.
type openAIStream struct {
	*openAnswer
	repair *streamRepair
	early  []chat.Chunk // pieces that arrived up to the first word, not handed out yet
	newest chat.Chunk   // the last piece that arrived. The one with the token count copies its id, time and model
}

// waitForFirstWord reads until the model has said, thought or done something. Groq, for example, first sends an empty
// piece, and Gemini can fail after it has already sent status 200.
func (stream *openAIStream) waitForFirstWord() error {
	for {
		chunk, err := stream.read()
		if err != nil {
			return err
		}
		stream.early = append(stream.early, chunk)
		if saysSomething(chunk) {
			return nil
		}
	}
}

func saysSomething(chunk chat.Chunk) bool {
	for _, choice := range chunk.Choices {
		delta := choice.Delta
		speaks := delta.Content != nil && *delta.Content != ""
		if speaks || delta.Reasoning != "" || len(delta.ToolCalls) > 0 || choice.FinishReason != nil {
			return true
		}
	}
	return false
}

// Next is part of the interface Stream.
func (stream *openAIStream) Next() (chat.Chunk, error) {
	if len(stream.early) > 0 {
		chunk := stream.early[0]
		stream.early = stream.early[1:]
		return chunk, nil
	}
	return stream.read()
}

// read returns the next useful piece, and after the last one the token count.
func (stream *openAIStream) read() (chat.Chunk, error) {
	if stream.isFinished {
		return chat.Chunk{}, io.EOF
	}
	// A stream is made of lines "data: {…}" with empty lines between them.
	for stream.scan() {
		line := stream.lines.Text()
		if strings.HasPrefix(line, "{") || strings.HasPrefix(line, "[") {
			return chat.Chunk{}, stream.brokenOff(line)
		}
		data, isData := strings.CutPrefix(line, "data:")
		if !isData {
			continue // such as OpenRouter's ": OPENROUTER PROCESSING", which only keeps the connection open
		}
		data = strings.TrimSpace(data)
		if data == "[DONE]" {
			return stream.finish()
		}
		chunk, err := stream.readChunk(data)
		if err != nil {
			return chat.Chunk{}, err
		}
		stream.newest = chunk
		if stream.repair.repair(&chunk) {
			return chunk, nil
		}
	}

	if err := stream.lines.Err(); err != nil {
		return chat.Chunk{}, stream.sender.explain(stream.ctx, err, BrokenAnswer)
	}
	// The connection was closed properly but without [DONE]. That is fine if the model had said that it is finished.
	return stream.finish()
}

// brokenOff reads the error that Gemini writes into a stream as bare JSON, spread over several lines.
func (stream *openAIStream) brokenOff(firstLine string) *Failure {
	whole := []byte(firstLine)
	for len(whole) < longestLine && stream.scan() {
		whole = append(whole, stream.lines.Bytes()...)
	}
	if told, isRefusal := readRefusal(whole); isRefusal {
		return stream.sender.refusedLate(told)
	}
	return stream.endedEarly()
}

func (stream *openAIStream) readChunk(data string) (chat.Chunk, error) {
	// Looking for the word first saves reading every piece twice.
	if strings.Contains(data, `"error"`) {
		if told, isRefusal := readRefusal([]byte(data)); isRefusal {
			return chat.Chunk{}, stream.sender.refusedLate(told)
		}
	}
	var chunk chat.Chunk
	if json.Unmarshal([]byte(data), &chunk) != nil {
		return chat.Chunk{}, stream.endedEarly()
	}
	return chunk, nil
}

// finish hands out the token count as the last piece.
func (stream *openAIStream) finish() (chat.Chunk, error) {
	if !stream.repair.isComplete() {
		return chat.Chunk{}, stream.endedEarly()
	}
	stream.isFinished = true
	usage := stream.repair.usage
	countReasoning(&usage)
	last := stream.newest
	return chat.Chunk{
		ID: last.ID, Object: last.Object, Created: last.Created, Model: last.Model,
		Choices: []chat.ChunkChoice{}, Usage: &usage,
	}, nil
}
