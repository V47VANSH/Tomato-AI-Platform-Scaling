package providers

import (
	"bytes"
	"context"
	"errors"
	"io"
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

const (
	longestCall  = 60 * time.Second
	largestReply = 10 << 20 // 10 MB
)

// WebService is an account at a web service that is no model (docs/decisions/0049).
type WebService struct {
	sender
}

// NewWebService connects to one service.
func NewWebService(account Account, client *http.Client) *WebService {
	return &WebService{sender{account: account, client: client}}
}

// Stream is part of the interface Provider. A web service has no words to stream, and nobody can choose it for a chat.
func (service *WebService) Stream(context.Context, chat.Request) (Stream, error) {
	return nil, &Failure{Kind: OurMistake, Provider: service.Name()}
}

// Work sends the call once. An answer that refuses the call is an answer too: the caller knows the service and can read it.
func (service *WebService) Work(ctx context.Context, request chat.Request) (chat.Completion, error) {
	ctx, stop := context.WithTimeoutCause(ctx, longestCall, ErrTooLong)
	defer stop()
	call, err := service.prepare(ctx, request)
	if err != nil {
		return chat.Completion{}, &Failure{Kind: OurMistake, Provider: service.Name(), Cause: withoutAddress(err)}
	}
	response, err := service.client.Do(call)
	if err != nil {
		return chat.Completion{}, service.explain(ctx, err, Unreachable)
	}
	defer response.Body.Close()
	if kind, isFailure := failureOf(response.StatusCode); isFailure {
		return chat.Completion{}, &Failure{
			Kind: kind, Provider: service.Name(), Status: response.StatusCode, RetryAfter: readRetryAfter(response.Header, time.Now()),
		}
	}

	body, err := io.ReadAll(io.LimitReader(response.Body, largestReply+1))
	if err != nil {
		return chat.Completion{}, service.explain(ctx, err, BrokenAnswer)
	}
	if len(body) > largestReply {
		return chat.Completion{}, &Failure{
			Kind: CallersMistake, Provider: service.Name(), Status: response.StatusCode, Explanation: "The answer is larger than 10 MB.",
		}
	}
	reply := chat.Reply{Status: response.StatusCode, ContentType: response.Header.Get("Content-Type"), Body: body}
	return chat.Completion{Reply: &reply}, nil
}

func (service *WebService) prepare(ctx context.Context, request chat.Request) (*http.Request, error) {
	approved, isGood := chat.ReadApprovedCall(request.Model)
	if !isGood || request.Call == nil {
		return nil, errors.New("this is no call to a web service")
	}
	address := service.account.BaseURL + approved.Path + request.Call.Rest
	if request.Call.Query != "" {
		address += "?" + request.Call.Query
	}
	call, err := http.NewRequestWithContext(ctx, approved.Method, address, bytes.NewReader(request.Call.Body))
	if err != nil {
		return nil, err
	}
	// Of the caller's headers only these two. The others are about us, such as the key with which the caller came.
	setIfThere(call.Header, "Content-Type", request.Call.ContentType)
	setIfThere(call.Header, "Accept", request.Call.Accept)
	call.Header.Set("User-Agent", "llm-gateway/1.0")
	if service.account.Key != "" {
		call.Header.Set("Authorization", "Bearer "+service.account.Key)
	}
	for name, value := range service.account.Headers {
		call.Header.Set(name, value)
	}
	return call, nil
}

func setIfThere(header http.Header, name, value string) {
	if value != "" {
		header.Set(name, value)
	}
}

// failureOf sorts out the answers that are not for the caller, because they are about us or about the service's health.
func failureOf(status int) (kind FailureKind, isFailure bool) {
	switch {
	case status == http.StatusTooManyRequests:
		return RateLimited, true
	case status >= http.StatusInternalServerError, status == http.StatusRequestTimeout:
		return ServerError, true
	case status == http.StatusUnauthorized, status == http.StatusPaymentRequired, status == http.StatusForbidden, status == http.StatusProxyAuthRequired:
		return OurMistake, true // our key, or our contract
	case status >= http.StatusMultipleChoices && status < http.StatusBadRequest:
		return OurMistake, true // we never follow it, so the approved address is wrong
	}
	return "", false
}
