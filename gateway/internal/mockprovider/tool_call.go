package mockprovider

import (
	"crypto/rand"
	"net/http"
	"time"
)

// toolArgumentPieces are the arguments of every tool call, cut as a real provider might cut them when streaming.
// Joined together they are {"mock_argument": "mock value"}. No single piece is valid JSON, and that is the point:
// code that reads each piece alone must fail a test.
var toolArgumentPieces = []string{`{"mock_`, `argument": "mo`, `ck value`, `"}`}

// answerWithTool calls a tool. Once the caller sends back the tool's result, it answers in words, as a real model
// would. Without that, an agent that repeats "call the tool, send the result" would never finish.
func (provider *mockProvider) answerWithTool(response http.ResponseWriter, request *http.Request, chat chatRequest, receivedAt time.Time) {
	lastMessage := chat.Messages[len(chat.Messages)-1]
	if lastMessage.Role == "tool" {
		provider.sendAnswer(response, request, chat, answerInWords(chat, answerText, receivedAt))
		return
	}
	if len(chat.Tools) == 0 {
		sendError(response, http.StatusBadRequest, "invalid_request_error", "invalid_request",
			"mock-tool-call needs at least one tool in the request")
		return
	}
	provider.sendAnswer(response, request, chat, answerWithToolCall(chat, chat.Tools[0].Function.Name, toolArgumentPieces, receivedAt))
}

// answerWithToolCall prepares an answer that calls one tool. The pieces, joined together, are its arguments.
func answerWithToolCall(chat chatRequest, toolName string, argumentPieces []string, receivedAt time.Time) answer {
	callID := "call_mock_" + rand.Text()

	// The first piece names the tool. The pieces after it only add to the arguments.
	pieces := []messagePiece{{
		Role: "assistant",
		ToolCalls: []toolCallPiece{
			{Index: 0, ID: callID, Type: "function", Function: functionPiece{Name: toolName}},
		},
	}}
	allArguments := ""
	for _, argumentPiece := range argumentPieces {
		allArguments += argumentPiece
		pieces = append(pieces, messagePiece{
			ToolCalls: []toolCallPiece{{Index: 0, Function: functionPiece{Arguments: argumentPiece}}},
		})
	}

	call := toolCall{ID: callID, Type: "function", Function: calledFunction{Name: toolName, Arguments: allArguments}}
	return answer{
		id:           newAnswerID(),
		receivedAt:   receivedAt,
		model:        chat.Model,
		message:      answerMessage{Role: "assistant", ToolCalls: []toolCall{call}},
		pieces:       pieces,
		finishReason: "tool_calls",
		usage:        countUsage(chat, len(pieces)),
	}
}
