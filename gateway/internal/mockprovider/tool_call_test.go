package mockprovider

import (
	"encoding/json"
	"fmt"
	"net/http"
	"testing"
)

const (
	twoTools        = `[{"type": "function", "function": {"name": "lookup_order"}}, {"type": "function", "function": {"name": "issue_refund"}}]`
	question        = `{"role": "user", "content": "Where is my order?"}`
	resultOfTheTool = `{"role": "tool", "tool_call_id": "call_1", "content": "On its way"}`
)

func toolRequest(stream bool, tools string, messages string) string {
	return fmt.Sprintf(`{"model": "mock-tool-call", "stream": %t, "tools": %s, "messages": [%s]}`, stream, tools, messages)
}

// checkArguments fails the test unless the text is the JSON that the README promises.
func checkArguments(t *testing.T, text string) {
	t.Helper()
	var arguments map[string]string
	if err := json.Unmarshal([]byte(text), &arguments); err != nil {
		t.Fatalf("the arguments are not JSON: %v\n%s", err, text)
	}
	if len(arguments) != 1 || arguments["mock_argument"] != "mock value" {
		t.Errorf("wrong arguments: %v", arguments)
	}
}

func TestPlainToolCall(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, toolRequest(false, twoTools, question))

	completion := readAs[chatCompletion](t, answer)
	choice := completion.Choices[0]
	if choice.FinishReason != "tool_calls" || choice.Message.Content != nil {
		t.Errorf("wrong choice: %+v", choice)
	}
	if len(choice.Message.ToolCalls) != 1 {
		t.Fatalf("got %d tool calls, expected 1", len(choice.Message.ToolCalls))
	}
	call := choice.Message.ToolCalls[0]
	if call.ID == "" || call.Type != "function" || call.Function.Name != "lookup_order" {
		t.Errorf("wrong call: %+v", call)
	}
	checkArguments(t, call.Function.Arguments)
	if completion.Usage.CompletionTokens != 5 { // the tool's name and four pieces of arguments
		t.Errorf("counted %d tokens, expected 5", completion.Usage.CompletionTokens)
	}
}

func TestStreamedToolCallArrivesInPieces(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, toolRequest(true, twoTools, question))

	chunks, isComplete := readChunks(t, answer.Body.String())
	if !isComplete || len(chunks) != 6 { // the name, four pieces of arguments, and why it ended
		t.Fatalf("got %d chunks, complete: %v", len(chunks), isComplete)
	}

	first := chunks[0].Choices[0].Delta.ToolCalls[0]
	if first.ID == "" || first.Function.Name != "lookup_order" {
		t.Errorf("the first piece does not name the call: %+v", first)
	}

	arguments := ""
	for _, chunk := range chunks[:5] {
		piece := chunk.Choices[0].Delta.ToolCalls[0].Function.Arguments
		if json.Valid([]byte(piece)) {
			t.Errorf("the piece %q is valid JSON alone, so it would not catch a careless reader", piece)
		}
		arguments += piece
	}
	checkArguments(t, arguments)

	if reason := chunks[5].Choices[0].FinishReason; reason == nil || *reason != "tool_calls" {
		t.Error("the last chunk does not say that a tool was called")
	}
}

func TestToolResultIsAnsweredInWords(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, toolRequest(false, twoTools, question+","+resultOfTheTool))

	choice := readAs[chatCompletion](t, answer).Choices[0]
	if choice.FinishReason != "stop" || choice.Message.Content == nil || len(choice.Message.ToolCalls) != 0 {
		t.Errorf("wrong choice: %+v", choice)
	}
}

func TestToolCallWithoutToolsIsRefused(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, toolRequest(false, "[]", question))

	if answer.Code != http.StatusBadRequest {
		t.Errorf("status is %d, expected 400", answer.Code)
	}
}
