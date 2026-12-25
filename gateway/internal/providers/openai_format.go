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
	account Account
	client  *http.Client
	limits  TimeLimits
}

// Account is where a provider is, and what proves to it that we may ask.
type Account struct {
	Name    string
	BaseURL string            // ends before "/chat/completions"
	Key     string            // empty: it needs none
	Headers map[string]string // what some servers want besides the key
}

// TimeLimits say how long one attempt may take.
type TimeLimits struct {
	FirstWord time.Duration // or first thought
	Whole     time.Duration
}

// DefaultTimeLimits are those of docs/architecture-v4.md, "One request, step by step".
var DefaultTimeLimits = TimeLimits{FirstWord: 10 * time.Second, Whole: 60 * time.Second}

// largestRefusal protects our memory from an error answer that never stops.
const largestRefusal = 1 << 20 // 1 MB

// The reasons why we end a request ourselves. context.Cause tells later which one it was.
var (
	errNoFirstWord = errors.New("no first word in time")
	errTooLong     = errors.New("the answer took too long")
)

// NewOpenAIFormat connects to one provider.
func NewOpenAIFormat(account Account, client *http.Client, limits TimeLimits) *OpenAIFormat {
	return &OpenAIFormat{account: account, client: client, limits: limits}
}

// Name is part of the interface Provider.
func (provider *OpenAIFormat) Name() string {
	return provider.account.Name
}

// send makes the request and returns the answer once its headers are there and say 200.
func (provider *OpenAIFormat) send(ctx context.Context, request chat.Request) (*http.Response, error) {
	request.Tomato = nil // our own extension is no business of a provider
	body, err := json.Marshal(request)
	if err != nil {
		return nil, &Failure{Kind: CallersMistake, Provider: provider.account.Name, Cause: err}
	}
	call, err := http.NewRequestWithContext(ctx, http.MethodPost, provider.account.BaseURL+"/chat/completions", bytes.NewReader(body))
	if err != nil {
		return nil, &Failure{Kind: OurMistake, Provider: provider.account.Name, Cause: err} // the address is wrong
	}
	call.Header.Set("Content-Type", "application/json")
	call.Header.Set("User-Agent", "llm-gateway/1.0") // some providers refuse Go's own name for itself
	if provider.account.Key != "" {
		call.Header.Set("Authorization", "Bearer "+provider.account.Key)
	}
	for name, value := range provider.account.Headers {
		call.Header.Set(name, value)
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
	body, _ := io.ReadAll(io.LimitReader(response.Body, largestRefusal))
	told, _ := readRefusal(body)
	return &Failure{
		Kind:        kindOf(response.StatusCode, told.Message),
		Provider:    provider.account.Name,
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
	return &Failure{Kind: kind, Provider: provider.account.Name, Status: status, Explanation: told.Message}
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
	return &Failure{Kind: kind, Provider: provider.account.Name, Cause: withoutAddress(err)}
}

// withoutAddress takes the address out of an error, because a custom model's address can hold a secret.
func withoutAddress(err error) error {
	if withAddress, ok := errors.AsType[*url.Error](err); ok {
		return withAddress.Err
	}
	return err
}
