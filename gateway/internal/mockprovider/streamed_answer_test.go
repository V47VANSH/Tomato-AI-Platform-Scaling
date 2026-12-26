package mockprovider

import (
	"bufio"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

const (
	streamedRequest          = `{"model": "mock-ok", "stream": true, "messages": [{"role": "user", "content": "Where is my order?"}]}`
	streamedRequestWithUsage = `{"model": "mock-ok", "stream": true, "stream_options": {"include_usage": true}, "messages": [{"role": "user", "content": "Where is my order?"}]}`
)

// readChunks turns a streamed answer back into chunks. It also says whether the stream ended properly with [DONE].
func readChunks(t *testing.T, stream string) (chunks []chatChunk, isComplete bool) {
	t.Helper()
	lines := bufio.NewScanner(strings.NewReader(stream))
	for lines.Scan() {
		data, isEvent := strings.CutPrefix(lines.Text(), "data: ")
		if !isEvent {
			continue
		}
		if data == "[DONE]" {
			return chunks, true
		}
		var chunk chatChunk
		if err := json.Unmarshal([]byte(data), &chunk); err != nil {
			t.Fatalf("a chunk is not JSON: %v\n%s", err, data)
		}
		chunks = append(chunks, chunk)
	}
	return chunks, false
}

func TestStreamedWordsGiveTheSameText(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, streamedRequest)
	if kind := answer.Header().Get("Content-Type"); kind != "text/event-stream" {
		t.Errorf("content type is %q", kind)
	}

	chunks, isComplete := readChunks(t, answer.Body.String())
	if !isComplete {
		t.Error("the stream did not end with [DONE]")
	}
	if len(chunks) != 10 { // 9 words, then why it ended
		t.Fatalf("got %d chunks, expected 10", len(chunks))
	}

	text := ""
	for _, chunk := range chunks {
		text += chunk.Choices[0].Delta.Content
		if chunk.ID != chunks[0].ID {
			t.Error("the chunks have different ids")
		}
		if chunk.Usage != nil {
			t.Error("usage was sent without being asked for")
		}
	}
	if text != answerText {
		t.Errorf("the pieces give %q", text)
	}
	if role := chunks[0].Choices[0].Delta.Role; role != "assistant" {
		t.Errorf("the first piece has the role %q", role)
	}
	if reason := chunks[9].Choices[0].FinishReason; reason == nil || *reason != "stop" {
		t.Error("the last chunk does not say why the answer ended")
	}
}

func TestUsageComesLastWhenAskedFor(t *testing.T) {
	answer := send(NewServer(noDelays), "POST", chatAddress, streamedRequestWithUsage)

	chunks, _ := readChunks(t, answer.Body.String())
	last := chunks[len(chunks)-1]
	if expected := (tokenUsage{PromptTokens: 4, CompletionTokens: 9, TotalTokens: 13}); last.Usage == nil || *last.Usage != expected {
		t.Errorf("usage is %+v, expected %+v", last.Usage, expected)
	}
	if last.Choices == nil || len(last.Choices) != 0 {
		t.Errorf("choices must be an empty list, but are %v", last.Choices)
	}
}

// timeKeeper is a caller that notes when each piece of the answer arrives.
type timeKeeper struct {
	*httptest.ResponseRecorder // a struct without a name inside a struct lends it all its methods
	arrivals                   []time.Time
}

func (caller *timeKeeper) Flush() {
	caller.arrivals = append(caller.arrivals, time.Now())
}

func TestEveryWordLeavesOnTime(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		provider := NewServer(Settings{FirstWordDelay: 200 * time.Millisecond, WordDelay: 20 * time.Millisecond})
		caller := &timeKeeper{ResponseRecorder: httptest.NewRecorder()}

		start := time.Now()
		provider.ServeHTTP(caller, httptest.NewRequest("POST", chatAddress, strings.NewReader(streamedRequest)))

		for word := range 9 {
			expected := time.Duration(200+20*word) * time.Millisecond
			if arrived := caller.arrivals[word].Sub(start); arrived != expected {
				t.Errorf("word %d arrived after %s, expected %s", word, arrived, expected)
			}
		}
	})
}

func TestALongAnswerIsLongerThanAnyTestWaits(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		provider := NewServer(Settings{FirstWordDelay: 200 * time.Millisecond, WordDelay: 20 * time.Millisecond})
		recorder := httptest.NewRecorder()
		request := strings.Replace(streamedRequestWithUsage, "mock-ok", "mock-long", 1)

		start := time.Now()
		provider.ServeHTTP(recorder, httptest.NewRequest("POST", chatAddress, strings.NewReader(request)))

		if took := time.Since(start); took < time.Minute {
			t.Errorf("it took only %s", took)
		}
		chunks, isComplete := readChunks(t, recorder.Body.String())
		usage := chunks[len(chunks)-1].Usage
		if words := 350 * 9; !isComplete || usage == nil || usage.CompletionTokens != words || len(chunks) != words+2 {
			t.Errorf("got %d chunks, usage %+v, complete: %v", len(chunks), usage, isComplete)
		}
		if first := chunks[0].Choices[0].Delta.Content + chunks[1].Choices[0].Delta.Content; first != "This is " {
			t.Errorf("it begins with %q", first)
		}
	})
}

// The load tests subtract this time, and count the rest as our own delay.
func TestAnAnswerForTheLoadTestsTakesTwentySeconds(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		provider := NewServer(Settings{FirstWordDelay: 200 * time.Millisecond, WordDelay: 20 * time.Millisecond})
		request := strings.Replace(streamedRequest, "mock-ok", "mock-20-seconds", 1)
		start := time.Now()
		provider.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("POST", chatAddress, strings.NewReader(request)))
		if took := time.Since(start); took != 19_980*time.Millisecond {
			t.Errorf("it took %s, and tests/load/run.py reckons with 19.98 s", took)
		}
	})
}

func TestAStreamStopsWhenTheCallerLeaves(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		provider := NewServer(Settings{WordDelay: time.Second})
		ctx, stop := context.WithTimeout(t.Context(), 2500*time.Millisecond)
		defer stop()
		recorder := httptest.NewRecorder()

		provider.ServeHTTP(recorder, httptest.NewRequestWithContext(ctx, http.MethodPost, chatAddress, strings.NewReader(streamedRequest)))

		chunks, isComplete := readChunks(t, recorder.Body.String())
		if len(chunks) != 3 || isComplete { // at 0, 1 and 2 seconds
			t.Errorf("got %d chunks, complete: %v", len(chunks), isComplete)
		}
	})
}
