package gateway_test

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/records"
)

// traces returns the traces that wait in Redis, as they are.
func (platform *platform) traces() []string {
	entries, _ := platform.redis.DB(1).Stream(records.TraceStream) // an error means that there is none yet
	var texts []string
	for _, entry := range entries {
		texts = append(texts, entry.Values[1])
	}
	return texts
}

func TestTracesArriveWithoutPersonalData(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	for _, stream := range []string{"false", "true"} {
		body := `{"model": "auto", "stream": ` + stream + `, "messages": [{"role": "user", "content": "I am asha@example.com, call 98765 43210"}]}`
		if status, answer := platform.send(body); status != http.StatusOK {
			t.Fatalf("got %d %s", status, answer)
		}
	}
	eventually(t, "two traces", func() bool { return len(platform.traces()) == 2 })
	ledger := platform.usage()
	for _, text := range platform.traces() {
		if strings.Contains(text, "asha@") || strings.Contains(text, "43210") || !strings.Contains(text, "call [PHONE_1]") {
			t.Errorf("got %s", text)
		}
		var trace records.Trace
		if err := json.Unmarshal([]byte(text), &trace); err != nil {
			t.Fatal(err)
		}
		paid, isPaid := ledger[trace.RequestID]
		if !isPaid || paid.Cost != trace.Cost || paid.InputTokens != trace.InputTokens || paid.OutputTokens != trace.OutputTokens {
			t.Errorf("the ledger gets %+v, the trace says %s", paid, text)
		}
	}
}

func TestACallerWhoLeavesHasATrace(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	platform.askAndLeave(t)
	eventually(t, "the trace", func() bool { return len(platform.traces()) == 1 })
	if text := platform.traces()[0]; !strings.Contains(text, `"status_code":499`) || !strings.Contains(text, `"outcome":"caller_left"`) {
		t.Errorf("got %s", text)
	}
}

// Traces are the first thing we give up, and no caller notices.
func TestWithoutRoomForTracesAnswersGoOn(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok")
	platform.settings.TracesWaiting = 1
	platform.startGateway()
	platform.waitUntilReady()
	for range 3 {
		if status, answer := platform.send(`{"model": "auto", "messages": [{"role": "user", "content": "hello"}]}`); status != http.StatusOK {
			t.Fatalf("got %d %s", status, answer)
		}
	}
	platform.gateway.stopGateway()
	if err := <-platform.gateway.stopped; err != nil {
		t.Fatal(err)
	}
	if waiting := len(platform.traces()); waiting != 1 {
		t.Errorf("%d traces wait", waiting)
	}
	if paid := len(platform.usage()); paid != 3 {
		t.Errorf("%d are paid", paid)
	}
}
