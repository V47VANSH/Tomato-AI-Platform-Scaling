// Package providers sends requests to LLM providers and reads their answers.
//
// Most providers claim to speak OpenAI's format, and each does it a little differently. Some speak Anthropic's. This package
// hides the differences, so nothing outside it needs to know which provider answered.
package providers

import (
	"context"

	"tomato-ai-platform/gateway/internal/chat"
)

// Provider is anything that can answer a chat request.
//
// An interface lists methods, and every type that has them fits. Tests use this to put a pretend provider in the place
// of a real one. Python calls the same idea a Protocol.
//
// Every error that these methods return is a *Failure.
type Provider interface {
	// Name is how people and the chaos header call it, such as "groq".
	Name() string

	// Stream returns as soon as the first words are there. Until then, a failure can still be hidden by asking another
	// provider. The caller must close the stream. Who needs the answer in one piece gives the stream to Collect.
	Stream(ctx context.Context, request chat.Request) (Stream, error)
}

// TokenCounter is a provider that can also count a question without answering it.
type TokenCounter interface {
	CountTokens(ctx context.Context, request chat.Request) (int, error)
}

// Stream hands out an answer piece by piece.
type Stream interface {
	// Next waits for the next piece. After the last one it returns the error io.EOF, Go's usual sign for "that was all".
	//
	// The last piece has no choices and holds the token count. No other piece holds one.
	Next() (chat.Chunk, error)

	// Close ends the request to the provider. It is safe to call at any time, and more than once.
	Close()
}
