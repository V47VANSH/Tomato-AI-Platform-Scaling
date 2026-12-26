package guardrails

import (
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestAWholeAnswerIsRestored(t *testing.T) {
	_, hidden, err := HidePersonalData(readRequest(t, userSays(`"call 9876543210"`)))
	if err != nil {
		t.Fatal(err)
	}
	said := "I call [PHONE_1]"
	answer := chat.Completion{ID: "1", Choices: []chat.Choice{
		{Message: chat.AnswerMessage{Content: &said, Reasoning: "[PHONE_1]?"}},
		{Message: chat.AnswerMessage{ToolCalls: []chat.ToolCall{{ID: "x", Function: chat.CalledFunction{Name: "call", Arguments: `{"to":"[PHONE_1]"}`}}}}},
	}}
	restored := hidden.RestoreAnswer(answer)

	if first := restored.Choices[0].Message; *first.Content != "I call 9876543210" || first.Reasoning != "9876543210?" {
		t.Errorf("got %q and %q", *first.Content, first.Reasoning)
	}
	if second := restored.Choices[1].Message; second.Content != nil || second.ToolCalls[0].Function.Arguments != `{"to":"9876543210"}` || second.ToolCalls[0].ID != "x" {
		t.Errorf("got %+v", second)
	}
	// The hidden one is still needed: for a repair, and for the trace.
	if said != "I call [PHONE_1]" || answer.Choices[1].Message.ToolCalls[0].Function.Arguments != `{"to":"[PHONE_1]"}` {
		t.Errorf("the answer that came in was changed: %+v", answer)
	}
}

func TestOneMoreTextIsHidden(t *testing.T) {
	_, hidden, err := HidePersonalData(readRequest(t, userSays(`"call 9876543210"`)))
	if err != nil {
		t.Fatal(err)
	}
	if text := hidden.HideText("9876543210 or a@example.com"); text != "[PHONE_1] or [EMAIL_1]" {
		t.Errorf("got %q", text)
	}
	if text := hidden.Restore("[EMAIL_1]"); text != "a@example.com" {
		t.Errorf("got %q", text)
	}
}

func TestAnOriginalIsRestoredToo(t *testing.T) {
	_, hidden, err := HidePersonalData(readRequest(t, userSays(`"call 9876543210"`)))
	if err != nil {
		t.Fatal(err)
	}
	const asItCame = `{ "text": "[PHONE_1]" }`
	answer := chat.Completion{Original: []byte(asItCame)}
	if got := hidden.RestoreAnswer(answer); string(got.Original) != `{"text":"9876543210"}` {
		t.Errorf("got %s", got.Original)
	}
	if got := newHidden().RestoreAnswer(answer); string(got.Original) != asItCame {
		t.Errorf("nothing was hidden, and got %s", got.Original)
	}
	if got := hidden.RestoreAnswer(chat.Completion{}); got.Original != nil {
		t.Errorf("there was no original, and got %s", got.Original)
	}
}
