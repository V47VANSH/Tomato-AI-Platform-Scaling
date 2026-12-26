package mockprovider

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"
)

// largestBody is far more than any real request, and keeps one broken caller from filling the memory.
const largestBody = 10 * 1024 * 1024 // 10 MB

// answerChat answers a chat request. The model name in the request chooses the behaviour, so tests can run at the
// same time without sharing a setting.
//
// The star in *mockProvider means that the method uses the one shared provider and not a copy of it.
func (provider *mockProvider) answerChat(response http.ResponseWriter, request *http.Request) {
	receivedAt := time.Now()

	body, err := io.ReadAll(http.MaxBytesReader(response, request.Body, largestBody))
	if err != nil {
		sendUnreadableBody(response, err)
		return
	}
	provider.received.add(request.Header, body, receivedAt) // before reading it, so that broken requests are listed too

	chat, err := readChatRequest(body)
	if err != nil {
		sendError(response, http.StatusBadRequest, "invalid_request_error", "invalid_request", err.Error())
		return
	}

	switch chat.Model {
	case "mock-ok":
		provider.sendAnswer(response, request, chat, answerInWords(chat, answerText, receivedAt))
	case "mock-long":
		provider.sendAnswer(response, request, chat, answerInWords(chat, longText, receivedAt))
	case "mock-20-seconds":
		provider.sendAnswer(response, request, chat, answerInWords(chat, usualText, receivedAt))
	case "mock-tool-call":
		provider.answerWithTool(response, request, chat, receivedAt)
	case "mock-support":
		provider.sendAnswer(response, request, chat, helpCustomer(chat, receivedAt))
	case "mock-error-429":
		failWithTooManyRequests(response)
	case "mock-error-500":
		failWithServerError(response)
	case "mock-timeout":
		failWithSilence(request)
	case "mock-breaks-midway":
		provider.failMidway(response, request, chat, answerInWords(chat, answerText, receivedAt))
	default:
		// A strict answer, so that a wrong name in a test is noticed.
		message := fmt.Sprintf("The mock provider has no model named %q.", chat.Model)
		sendError(response, http.StatusNotFound, "invalid_request_error", "model_not_found", message)
	}
}

// sendAnswer sends the answer the way the caller asked for it.
func (provider *mockProvider) sendAnswer(response http.ResponseWriter, request *http.Request, chat chatRequest, reply answer) {
	if chat.Stream {
		provider.sendStreamedAnswer(response, request, reply, chat.StreamOptions.IncludeUsage)
	} else {
		provider.sendPlainAnswer(response, request, reply)
	}
}

func readChatRequest(body []byte) (chatRequest, error) {
	var chat chatRequest
	err := json.Unmarshal(body, &chat) // the & lets Unmarshal fill in our variable
	if err != nil {
		return chatRequest{}, fmt.Errorf("the body is not a valid chat request: %w", err)
	}
	if len(chat.Messages) == 0 {
		return chatRequest{}, errors.New("messages must contain at least one message")
	}
	return chat, nil
}

func sendUnreadableBody(response http.ResponseWriter, err error) {
	var tooLarge *http.MaxBytesError
	if errors.As(err, &tooLarge) { // true if the error is of this kind, like isinstance
		sendError(response, http.StatusRequestEntityTooLarge, "invalid_request_error", "request_too_large",
			"the request is larger than 10 MB")
		return
	}
	sendError(response, http.StatusBadRequest, "invalid_request_error", "invalid_request", "the request could not be read")
}
