package providers

import (
	"bytes"
	"context"
	"encoding/json/v2"
	"errors"
	"io"
	"net/http"
	"net/url"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// OpenAIFormat is the one adapter for every provider, because all of them offer an address in OpenAI's format
// (docs/decisions/0005).
type OpenAIFormat struct {
	name   string
	url    string
	key    string
	client *http.Client
	limits TimeLimits
}

// TimeLimits say how long one attempt may take.
type TimeLimits struct {
	FirstWord time.Duration // of a streamed answer. A whole answer gives no sign of life before it is finished
	Whole     time.Duration
}

// DefaultTimeLimits are those of docs/architecture-v1.md, "One request, step by step".
var DefaultTimeLimits = TimeLimits{FirstWord: 10 * time.Second, Whole: 60 * time.Second}

// largestAnswer protects our memory from a provider that never stops. A long answer is well below 1 MB.
const largestAnswer = 16 << 20 // 16 MB

// The reasons why we end a request ourselves. context.Cause tells later which one it was.
var (
	errNoFirstWord = errors.New("no first word in time")
	errTooLong     = errors.New("the answer took too long")
)

// NewOpenAIFormat connects to one provider. baseURL ends before "/chat/completions".
func NewOpenAIFormat(name, baseURL, key string, client *http.Client, limits TimeLimits) *OpenAIFormat {
	return &OpenAIFormat{name: name, url: baseURL + "/chat/completions", key: key, client: client, limits: limits}
}

// Name is part of the interface Provider.
func (provider *OpenAIFormat) Name() string {
	return provider.name
}

// Complete is part of the interface Provider.
func (provider *OpenAIFormat) Complete(ctx context.Context, request chat.Request) (chat.Completion, error) {
	ctx, stop := context.WithTimeoutCause(ctx, provider.limits.Whole, errTooLong)
	defer stop()

	request.Stream = false
	request.StreamOptions = nil // providers refuse it without a stream
	response, err := provider.send(ctx, request)
	if err != nil {
		return chat.Completion{}, err
	}
	defer response.Body.Close()

	body, err := io.ReadAll(io.LimitReader(response.Body, largestAnswer))
	if err != nil {
		return chat.Completion{}, provider.explain(ctx, err, BrokenAnswer)
	}
	return provider.readAnswer(body)
}

func (provider *OpenAIFormat) readAnswer(body []byte) (chat.Completion, error) {
	var answer chat.Completion
	if err := json.Unmarshal(body, &answer); err != nil || len(answer.Choices) == 0 {
		// Some providers report an error with status 200.
		if told, isRefusal := readRefusal(body); isRefusal {
			return chat.Completion{}, provider.refusedLate(told)
		}
		return chat.Completion{}, &Failure{Kind: BrokenAnswer, Provider: provider.name, Status: http.StatusOK}
	}
	repairAnswer(&answer)
	return answer, nil
}

// send makes the request and returns the answer once its headers are there and say 200.
func (provider *OpenAIFormat) send(ctx context.Context, request chat.Request) (*http.Response, error) {
	request.Tomato = nil // our own extension is no business of a provider
	body, err := json.Marshal(request)
	if err != nil {
		return nil, &Failure{Kind: CallersMistake, Provider: provider.name, Cause: err}
	}
	call, err := http.NewRequestWithContext(ctx, http.MethodPost, provider.url, bytes.NewReader(body))
	if err != nil {
		return nil, &Failure{Kind: OurMistake, Provider: provider.name, Cause: err} // the address is wrong
	}
	call.Header.Set("Content-Type", "application/json")
	call.Header.Set("User-Agent", "llm-gateway/1.0") // some providers refuse Go's own name for itself
	if provider.key != "" {
		call.Header.Set("Authorization", "Bearer "+provider.key)
	}

	response, err := provider.client.Do(call)
	if err != nil {
		return nil, provider.explain(ctx, err, Unreachable)
	}
	if response.StatusCode != http.StatusOK {
		defer response.Body.Close()
		return nil, provider.refused(response)
	}
	return response, nil
}

// refused turns an answer with an error status into a Failure.
func (provider *OpenAIFormat) refused(response *http.Response) *Failure {
	// If the body cannot be read, the status still says enough.
	body, _ := io.ReadAll(io.LimitReader(response.Body, largestAnswer))
	told, _ := readRefusal(body)
	return &Failure{
		Kind:        kindOf(response.StatusCode, told.Message),
		Provider:    provider.name,
		Status:      response.StatusCode,
		Explanation: told.Message,
		RetryAfter:  readRetryAfter(response.Header, time.Now()),
	}
}

// refusedLate is for an error that arrives after status 200. If it names no status, the provider has a problem.
func (provider *OpenAIFormat) refusedLate(told refusal) *Failure {
	status := told.status()
	kind := ServerError
	if status >= http.StatusBadRequest {
		kind = kindOf(status, told.Message)
	}
	return &Failure{Kind: kind, Provider: provider.name, Status: status, Explanation: told.Message}
}

// explain finds out why a request ended early. "otherwise" is the reason if neither we nor the caller ended it.
func (provider *OpenAIFormat) explain(ctx context.Context, err error, otherwise FailureKind) *Failure {
	kind := otherwise
	switch context.Cause(ctx) {
	case nil:
	case errNoFirstWord:
		kind = TooSlow
	case errTooLong:
		kind = TimedOut
	default:
		kind = CallerLeft
	}
	return &Failure{Kind: kind, Provider: provider.name, Cause: withoutAddress(err)}
}

// withoutAddress takes the address out of an error, because a custom model's address can hold a secret.
func withoutAddress(err error) error {
	if withAddress, ok := errors.AsType[*url.Error](err); ok {
		return withAddress.Err
	}
	return err
}
