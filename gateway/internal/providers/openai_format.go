package providers

import (
	"context"
	"encoding/json/v2"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
)

// OpenAIFormat is the adapter for nearly every provider, because they offer an address in OpenAI's format
// (docs/decisions/0005).
type OpenAIFormat struct {
	sender
}

// NewOpenAIFormat connects to one provider.
func NewOpenAIFormat(account Account, client *http.Client, limits TimeLimits) *OpenAIFormat {
	return &OpenAIFormat{sender{account: account, client: client, limits: limits}}
}

// Stream is part of the interface Provider.
func (provider *OpenAIFormat) Stream(ctx context.Context, request chat.Request) (Stream, error) {
	request.Tomato = nil // our own extension is no business of a provider
	request.Stream = true
	request.StreamOptions = askForUsage(request.StreamOptions)
	body, err := json.Marshal(request)
	if err != nil {
		return nil, &Failure{Kind: CallersMistake, Provider: provider.account.Name, Cause: err}
	}
	headers := map[string]string{}
	if provider.account.Key != "" {
		headers["Authorization"] = "Bearer " + provider.account.Key
	}
	answer, err := provider.open(ctx, "/chat/completions", body, headers)
	if err != nil {
		return nil, err
	}

	stream := &openAIStream{openAnswer: answer, repair: newStreamRepair()}
	if err := stream.waitForFirstWord(); err != nil {
		stream.Close()
		return nil, err
	}
	stream.hasBegun()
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
