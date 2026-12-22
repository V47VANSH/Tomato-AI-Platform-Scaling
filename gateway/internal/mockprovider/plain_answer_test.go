package mockprovider

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

const plainRequest = `{"model": "mock-ok", "messages": [{"role": "user", "content": "Where is my order?"}]}`

func TestPlainAnswer(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, plainRequest)
	if answer.Code != http.StatusOK {
		t.Fatalf("status is %d: %s", answer.Code, answer.Body)
	}

	completion := readAs[chatCompletion](t, answer)
	if completion.Object != "chat.completion" || completion.Model != "mock-ok" || completion.ID == "" {
		t.Errorf("wrong object, model or id: %+v", completion)
	}
	if len(completion.Choices) != 1 {
		t.Fatalf("got %d choices, expected 1", len(completion.Choices))
	}
	choice := completion.Choices[0]
	if choice.Message.Role != "assistant" || choice.FinishReason != "stop" {
		t.Errorf("wrong choice: %+v", choice)
	}
	if content := choice.Message.Content; content == nil || *content != answerText { // *content is the text the pointer leads to
		t.Error("the answer does not hold the fixed text")
	}
	if expected := (tokenUsage{PromptTokens: 4, CompletionTokens: 9, TotalTokens: 13}); completion.Usage != expected {
		t.Errorf("usage is %+v, expected %+v", completion.Usage, expected)
	}
}

// Inside synctest.Test the clock is a pretend one that jumps forward whenever everybody is waiting. The test takes no
// real time and can compare times exactly.
func TestPlainAnswerTakesAsLongAsItsWords(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		provider := NewServer(Settings{FirstWordDelay: 200 * time.Millisecond, WordDelay: 20 * time.Millisecond})

		start := time.Now()
		send(provider, "POST", chatAddress, plainRequest)

		// 200 ms until the first word, then 20 ms for each of the 8 words after it.
		if took := time.Since(start); took != 360*time.Millisecond {
			t.Errorf("the answer took %s, expected 360ms", took)
		}
	})
}

func TestNothingIsSentToACallerThatLeft(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, stop := context.WithTimeout(t.Context(), time.Second)
		defer stop()
		recorder := httptest.NewRecorder()

		NewServer(Settings{FirstWordDelay: time.Minute}).ServeHTTP(recorder,
			httptest.NewRequestWithContext(ctx, http.MethodPost, chatAddress, strings.NewReader(plainRequest)))

		if recorder.Body.Len() != 0 {
			t.Errorf("it said %s", recorder.Body)
		}
	})
}
