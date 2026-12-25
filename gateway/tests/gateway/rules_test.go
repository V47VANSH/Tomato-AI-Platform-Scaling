package gateway_test

import (
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

const anyQuestion = `{"model": "auto", "temperature": 1, "messages": [{"role": "user", "content": "hi"}]}`

func TestARouteWithRules(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok", "b/mock-ok")
	cool := 0.1
	platform.document.Routes[0].Targets[0].Rules = &config.RulesDocument{
		OnlyFor:  []config.ConditionDocument{{About: "label", Label: "region", Values: []string{"south"}}},
		Settings: config.ModelSettings{Temperature: &cool}, Headers: map[string]string{"X-Region": "south", "Authorization": "Bearer stolen"},
	}
	platform.startGateway()
	platform.waitUntilReady()

	_, header, _ := platform.post("/v1/chat/completions", newKey("first"), anyQuestion, "X-Tomato-Labels", "region=south")
	headers, body := platform.lastAsked()
	if header.Get("X-Tomato-Provider") != "a" || headers["X-Region"] != "south" || !strings.Contains(body, `"temperature":0.1`) {
		t.Errorf("%s got %v and %s", header.Get("X-Tomato-Provider"), headers, body)
	}
	_, header, _ = platform.post("/v1/chat/completions", newKey("first"), anyQuestion, "X-Tomato-Labels", "region=north")
	headers, body = platform.lastAsked()
	if header.Get("X-Tomato-Provider") != "b" || headers["X-Region"] != "" || !strings.Contains(body, `"temperature":1`) {
		t.Errorf("%s got %v and %s", header.Get("X-Tomato-Provider"), headers, body)
	}
	if status, _, answer := platform.post("/v1/chat/completions", newKey("first"), anyQuestion, "X-Tomato-Labels", "south"); status != http.StatusBadRequest {
		t.Errorf("a wrong label: %d %s", status, answer)
	}
}

// The second gateway knows from Redis which model the conversation had on the first.
func TestAConversationStaysWithItsModelOnEveryGateway(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok", "b/mock-ok")
	platform.document.Routes[0].KeepsModelSeconds = 600
	platform.startGateway()
	platform.waitUntilReady()
	ask := func(headers ...string) string {
		status, header, answer := platform.post("/v1/chat/completions", newKey("first"), anyQuestion, headers...)
		if status != http.StatusOK {
			t.Fatalf("got %d %s", status, answer)
		}
		return header.Get("X-Tomato-Provider")
	}
	if got := ask("X-Tomato-Session", "one", "X-Tomato-Chaos", "fail-provider=a"); got != "b" {
		t.Fatalf("%s answered", got)
	}

	platform.startGateway()
	platform.waitUntilReady()
	eventually(t, "the conversation goes on with b", func() bool { return ask("X-Tomato-Session", "one") == "b" })
	if got := ask("X-Tomato-Session", "another"); got != "a" {
		t.Errorf("another conversation got %s", got)
	}
	for _, name := range platform.redis.Keys() {
		if strings.Contains(name, "one") {
			t.Errorf("Redis shows the name of a conversation: %s", name)
		}
	}
}
