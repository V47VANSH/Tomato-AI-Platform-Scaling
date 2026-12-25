package pipeline

import (
	"io"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// watchedStream passes a stream on, counts what goes by, and gives the permit back when it ends, however it ends. A
// provider that breaks off in the middle has failed, although it began well.
type watchedStream struct {
	stream     providers.Stream
	permit     *permit
	meter      *meter
	name       string // of the model, as callers know it
	hasEnded   bool
	wasStopped bool // by us, in the middle

	// For the trace.
	begun   time.Time
	took    time.Duration      // from the first word to the end
	failure *providers.Failure // nil: it arrived completely
}

// Next is part of the interface providers.Stream.
func (watched *watchedStream) Next() (chat.Chunk, error) {
	chunk, err := watched.stream.Next()
	if err == io.EOF {
		watched.end(nil)
		return chunk, err
	}
	if err != nil {
		watched.end(asFailure(err))
		return chunk, err
	}
	watched.meter.watch(&chunk)
	chunk.Model = watched.name // not the provider's own name, which can change without the caller knowing
	return chunk, nil
}

// Close is part of the interface providers.Stream. Before the end it means that the caller hung up.
func (watched *watchedStream) Close() {
	watched.stream.Close()
	watched.end(&providers.Failure{Kind: providers.CallerLeft})
}

// stop ends an answer that we do not want to hear to its end. The provider has done nothing wrong.
func (watched *watchedStream) stop() {
	watched.wasStopped = true
	watched.stream.Close()
	watched.end(nil)
}

func (watched *watchedStream) end(failure *providers.Failure) {
	if !watched.hasEnded {
		watched.hasEnded = true
		watched.failure, watched.took = failure, time.Since(watched.begun)
		watched.permit.finish(failure)
	}
}
