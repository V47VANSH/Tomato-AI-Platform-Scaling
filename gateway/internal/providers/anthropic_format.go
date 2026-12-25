package providers

import (
	"context"
	"encoding/json/v2"
	"errors"
	"io"
	"maps"
	"net/http"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/anthropic"
	"tomato-ai-platform/gateway/internal/chat"
)

// AnthropicFormat is the adapter for a provider that speaks Anthropic's Messages format (docs/decisions/0043).
type AnthropicFormat struct {
	sender
}

// AnthropicTimeLimits are longer than the others. These models think before they speak, and write whole files for programs
// such as Claude Code. So an answer may take long, as long as something arrives: the provider sends a sign of life when it
// has nothing to say. The whole must end before the money that was reserved for it is free again, which is after 5 minutes.
var AnthropicTimeLimits = TimeLimits{FirstWord: 20 * time.Second, Whole: 4 * time.Minute, Silence: 60 * time.Second}

// formatVersion says which version of the format we write. A caller who speaks the format brings their own.
const formatVersion = "2026-10-21"

// NewAnthropicFormat connects to one provider.
func NewAnthropicFormat(account Account, client *http.Client, limits TimeLimits) *AnthropicFormat {
	return &AnthropicFormat{sender{account: account, client: client, limits: limits}}
}

// Stream is part of the interface Provider.
func (provider *AnthropicFormat) Stream(ctx context.Context, request chat.Request) (Stream, error) {
	body, err := anthropic.WriteQuestion(request)
	if err != nil {
		return nil, provider.cannotAsk(err)
	}
	answer, err := provider.open(ctx, request, "/messages", body, provider.headersFor(request))
	if err != nil {
		return nil, err
	}

	stream := &anthropicStream{openAnswer: answer, reader: anthropic.Reader{KeepsOriginals: request.Original != nil}}
	if err := stream.waitForBeginning(); err != nil {
		stream.Close()
		return nil, err
	}
	stream.hasBegun()
	return stream, nil
}

// CountTokens is part of the interface TokenCounter.
func (provider *AnthropicFormat) CountTokens(ctx context.Context, request chat.Request) (int, error) {
	body, err := anthropic.WriteCount(request)
	if err != nil {
		return 0, provider.cannotAsk(err)
	}
	ctx, stop := context.WithTimeoutCause(ctx, provider.limits.FirstWord, errNoFirstWord)
	defer stop()
	response, err := provider.send(ctx, request, "/messages/count_tokens", body, provider.headersFor(request))
	if err != nil {
		return 0, err
	}
	defer response.Body.Close()
	var counted struct {
		InputTokens int `json:"input_tokens"`
	}
	if err := json.UnmarshalRead(io.LimitReader(response.Body, largestRefusal), &counted); err != nil {
		return 0, provider.explain(ctx, err, BrokenAnswer)
	}
	return counted.InputTokens, nil
}

func (provider *AnthropicFormat) cannotAsk(err error) *Failure {
	return &Failure{Kind: CallersMistake, Provider: provider.account.Name, Explanation: err.Error()}
}

func (provider *AnthropicFormat) headersFor(request chat.Request) map[string]string {
	headers := map[string]string{"Anthropic-Version": formatVersion}
	if request.Original != nil {
		maps.Copy(headers, request.Original.Headers)
	}
	if provider.account.Key != "" {
		headers["X-Api-Key"] = provider.account.Key
	}
	return headers
}

// anthropicStream reads one streamed answer in Anthropic's format.
type anthropicStream struct {
	*openAnswer
	reader     anthropic.Reader
	early      []chat.Chunk // pieces that arrived until the model began, not handed out yet
	hasCounted bool
}

// waitForBeginning reads until the model speaks, thinks or acts. A thought is enough, also if the caller will not see it:
// waiting for the first word could take a minute.
func (stream *anthropicStream) waitForBeginning() error {
	for !stream.reader.HasBegun {
		piece, isUseful, err := stream.readEvent()
		if err != nil {
			return err
		}
		if isUseful {
			stream.early = append(stream.early, piece)
		}
	}
	return nil
}

// Next is part of the interface Stream.
func (stream *anthropicStream) Next() (chat.Chunk, error) {
	if len(stream.early) > 0 {
		piece := stream.early[0]
		stream.early = stream.early[1:]
		return piece, nil
	}
	return stream.read()
}

// read returns the next useful piece, and after the last one the token count.
func (stream *anthropicStream) read() (chat.Chunk, error) {
	if stream.hasCounted {
		return chat.Chunk{}, io.EOF
	}
	for !stream.reader.IsFinished {
		piece, isUseful, err := stream.readEvent()
		if err != nil || isUseful {
			return piece, err
		}
	}
	stream.isFinished, stream.hasCounted = true, true
	return stream.reader.Usage(), nil
}

// readEvent waits for the next event. It is a line "event: …" and a line "data: {…}", and its name is in the data too.
func (stream *anthropicStream) readEvent() (piece chat.Chunk, isUseful bool, err error) {
	for stream.scan() {
		data, isData := strings.CutPrefix(stream.lines.Text(), "data:")
		if !isData {
			continue
		}
		piece, isUseful, err := stream.reader.Read([]byte(data))
		if err != nil {
			return chat.Chunk{}, false, stream.brokenOff(err)
		}
		return piece, isUseful, nil
	}
	if err := stream.lines.Err(); err != nil {
		return chat.Chunk{}, false, stream.sender.explain(stream.ctx, err, BrokenAnswer)
	}
	return chat.Chunk{}, false, stream.endedEarly()
}

func (stream *anthropicStream) brokenOff(err error) *Failure {
	told, isTold := errors.AsType[*anthropic.ProviderError](err)
	if !isTold {
		return stream.endedEarly()
	}
	status := told.StatusOf()
	return &Failure{Kind: kindOf(status, told.Message), Provider: stream.sender.Name(), Status: status, Explanation: told.Message}
}
