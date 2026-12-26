package providers

import (
	"errors"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func embedding() chat.Request {
	return chat.Request{Model: "some-model", Task: chat.Embedding, Unknown: []byte(`{"input":["Hello"]}`)}
}

func TestTheAnswerToATask(t *testing.T) {
	const good = `{"data":[{"index":0,"embedding":[0.5,1]}],"usage":{"prompt_tokens":3}}`
	connection := saying(good)
	if _, err := connect(connection).Work(t.Context(), embedding()); err != nil {
		t.Fatal(err)
	}
	if address := connection.asked.URL.String(); address != "https://provider.example/v1/embeddings" {
		t.Errorf("asked %s", address)
	}

	// Spaces after the JSON mean nothing, so they can fill an answer up to the last allowed byte.
	full := good + strings.Repeat(" ", largestTaskAnswer-len(good))
	if _, err := connect(saying(full)).Work(t.Context(), embedding()); err != nil {
		t.Errorf("32 MB are allowed, got %v", err)
	}
	_, err := connect(saying(full+" ")).Work(t.Context(), embedding())
	expectFailure(t, err, CallersMistake)
}

func TestATaskThatFails(t *testing.T) {
	for name, test := range map[string]struct {
		connection *pretendConnection
		kind       FailureKind
	}{
		"no connection":   {&pretendConnection{fails: errors.New("refused")}, Unreachable},
		"it breaks off":   {&pretendConnection{parts: []part{{text: `{"data"`}, {err: errors.New("reset")}}}, BrokenAnswer},
		"it is no answer": {saying(`{"data":[]}`), BrokenAnswer},
	} {
		t.Run(name, func(t *testing.T) {
			_, err := connect(test.connection).Work(t.Context(), embedding())
			expectFailure(t, err, test.kind)
		})
	}
}
