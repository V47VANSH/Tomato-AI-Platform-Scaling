package providers

import (
	"bufio"
	"context"
	"encoding/json/v2"
	"errors"
	"io"
	"net/http"
	"strings"
	"sync"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// longestLine is the most memory that one piece of an answer may take.
const longestLine = 4 << 20 // 4 MB

// longestGoodbye is how long the end of a finished answer may take before we give up its connection.
const longestGoodbye = time.Second

var errEndedEarly = errors.New("the stream ended before the answer did")

// openAIStream reads one streamed answer. It is not safe for use by two goroutines at once.
type openAIStream struct {
	provider *OpenAIFormat
	ctx      context.Context
	stop     context.CancelCauseFunc
	body     io.ReadCloser
	lines    *bufio.Scanner
	repair   *streamRepair

	early      []chat.Chunk // pieces that arrived up to the first word, not handed out yet
	newest     chat.Chunk   // the last piece that arrived. The one with the token count copies its id, time and model
	isFinished bool
	closeOnce  sync.Once
}

// Stream is part of the interface Provider.
func (provider *OpenAIFormat) Stream(ctx context.Context, request chat.Request) (Stream, error) {
	ctx, stop := context.WithCancelCause(ctx)
	wholeTimer := time.AfterFunc(provider.limits.Whole, func() { stop(errTooLong) })
	context.AfterFunc(ctx, func() { wholeTimer.Stop() }) // no timer stays behind when the stream is closed

	firstWordTimer := time.AfterFunc(provider.limits.FirstWord, func() { stop(errNoFirstWord) })
	defer firstWordTimer.Stop()

	request.Stream = true
	request.StreamOptions = askForUsage(request.StreamOptions)
	response, err := provider.send(ctx, request)
	if err != nil {
		stop(nil)
		return nil, err
	}

	stream := newStream(ctx, stop, provider, response)
	if err := stream.waitForFirstWord(); err != nil {
		stream.Close()
		return nil, err
	}
	return stream, nil
}

// askForUsage always asks for the token count, because the cost depends on it. Whether the caller sees it is decided later.
func askForUsage(options *chat.StreamOptions) *chat.StreamOptions {
	withUsage := chat.StreamOptions{}
	if options != nil {
		withUsage = *options // a copy. The caller's own request stays as it is
	}
	withUsage.IncludeUsage = true
	return &withUsage
}

func newStream(ctx context.Context, stop context.CancelCauseFunc, provider *OpenAIFormat, response *http.Response) *openAIStream {
	lines := bufio.NewScanner(response.Body)
	lines.Buffer(make([]byte, 0, 4<<10), longestLine)
	return &openAIStream{
		provider: provider, ctx: ctx, stop: stop, body: response.Body, lines: lines, repair: newStreamRepair(),
	}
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

// Close is part of the interface Stream.
func (stream *openAIStream) Close() {
	stream.closeOnce.Do(func() {
		if stream.isFinished {
			go stream.sayGoodbye() // in a goroutine of its own, so that nobody waits for it
			return
		}
		stream.hangUp()
	})
}

// hangUp ends the request at once. The provider notices and stops working on it.
func (stream *openAIStream) hangUp() {
	stream.stop(nil)
	_ = stream.body.Close() // nothing is left to do if this fails
}

// sayGoodbye reads the few bytes that follow [DONE]. Go uses a connection again only if it was read to its end, and a new
// one to a real provider takes longer than all our own work together.
func (stream *openAIStream) sayGoodbye() {
	tooLong := time.AfterFunc(longestGoodbye, stream.hangUp)
	defer tooLong.Stop()
	_, _ = io.Copy(io.Discard, stream.body) // if this fails, the connection is not used again, and that is all
	stream.hangUp()
}

// read returns the next useful piece, and after the last one the token count.
func (stream *openAIStream) read() (chat.Chunk, error) {
	if stream.isFinished {
		return chat.Chunk{}, io.EOF
	}
	// A stream is made of lines "data: {…}" with empty lines between them.
	for stream.lines.Scan() {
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
		return chat.Chunk{}, stream.provider.explain(stream.ctx, err, BrokenAnswer)
	}
	// The connection was closed properly but without [DONE]. That is fine if the model had said that it is finished.
	return stream.finish()
}

// brokenOff reads the error that Gemini writes into a stream as bare JSON, spread over several lines.
func (stream *openAIStream) brokenOff(firstLine string) *Failure {
	whole := []byte(firstLine)
	for len(whole) < longestLine && stream.lines.Scan() {
		whole = append(whole, stream.lines.Bytes()...)
	}
	if told, isRefusal := readRefusal(whole); isRefusal {
		return stream.provider.refusedLate(told)
	}
	return stream.endedEarly()
}

func (stream *openAIStream) readChunk(data string) (chat.Chunk, error) {
	// Looking for the word first saves reading every piece twice.
	if strings.Contains(data, `"error"`) {
		if told, isRefusal := readRefusal([]byte(data)); isRefusal {
			return chat.Chunk{}, stream.provider.refusedLate(told)
		}
	}
	var chunk chat.Chunk
	if json.Unmarshal([]byte(data), &chunk) != nil {
		return chat.Chunk{}, stream.endedEarly()
	}
	return chunk, nil
}

func (stream *openAIStream) endedEarly() *Failure {
	return &Failure{Kind: BrokenAnswer, Provider: stream.provider.Name(), Status: http.StatusOK, Cause: errEndedEarly}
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
