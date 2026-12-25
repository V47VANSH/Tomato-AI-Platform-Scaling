package gateway_test

import (
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/config"
)

// Callers who speak Anthropic's format, such as Claude Code, and providers who speak it. Each may meet the other kind.

const messageBody = `{"model": "MODEL", "max_tokens": 200, "stream": STREAM, "thinking": {"type": "adaptive"},
	"system": [{"type": "text", "text": "Be kind.", "cache_control": {"type": "ephemeral"}}],
	"tools": [{"name": "get_order", "input_schema": {"type": "object"}}],
	"messages": [{"role": "user", "content": "Call 98765 43210 today"}]}`

// startWithClaude has the provider "claude", which speaks Anthropic's format, and "groq", which does not.
func startWithClaude(t *testing.T, models ...string) *platform {
	t.Helper()
	platform := newPlatform(t, manyPlaces, models...)
	for position := range platform.document.Providers {
		if platform.document.Providers[position].Name == "claude" {
			platform.document.Providers[position].Format = config.AnthropicFormat
		}
	}
	platform.startGateway()
	platform.waitUntilReady()
	return platform
}

// sendMessage asks as Claude Code does: with the key in a header of its own.
func (platform *platform) sendMessage(path, key, model string, stream bool) (status int, header http.Header, answer string) {
	platform.t.Helper()
	body := strings.NewReplacer("MODEL", model, "STREAM", map[bool]string{true: "true", false: "false"}[stream]).Replace(messageBody)
	request, err := http.NewRequestWithContext(platform.t.Context(), http.MethodPost, "http://"+platform.address+path+"?beta=true", strings.NewReader(body))
	if err != nil {
		platform.t.Fatal(err)
	}
	request.Header.Set("X-Api-Key", key)
	request.Header.Set("Anthropic-Version", "2023-06-01")
	request.Header.Set("Anthropic-Beta", "one-2026-01-01,two-2026-02-02")
	request.Header.Set("Anthropic-Workspace-Id", "wrkspc_of_somebody_else")
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	text, err := io.ReadAll(response.Body)
	if err != nil {
		platform.t.Fatal(err)
	}
	return response.StatusCode, response.Header, string(text)
}

// lastAsked returns what the provider received.
func (platform *platform) lastAsked() (headers map[string]string, body string) {
	platform.t.Helper()
	response, err := http.Get(platform.mock.URL + "/mock/requests")
	var received struct {
		Requests []struct {
			Headers map[string]string `json:"headers"`
			Body    string            `json:"body"`
		} `json:"requests"`
	}
	readJSON(platform.t, response, err, &received)
	if len(received.Requests) == 0 {
		platform.t.Fatal("the provider was not asked")
	}
	last := received.Requests[len(received.Requests)-1]
	return last.Headers, last.Body
}

func TestClaudeCodeReachesClaude(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-echo")
	status, header, answer := platform.sendMessage("/v1/messages", newKey("first"), "claude/mock-echo", true)
	if status != http.StatusOK || header.Get("X-Tomato-Model") != "claude/mock-echo" || header.Get("Content-Type") != "text/event-stream" {
		t.Fatalf("got %d, %v, %s", status, header, answer)
	}

	headers, asked := platform.lastAsked()
	if strings.Contains(asked, "98765") || !strings.Contains(asked, "[PHONE_1]") {
		t.Errorf("the phone number left the house: %s", asked)
	}
	for _, kept := range []string{`"cache_control":{"type":"ephemeral"}`, `"thinking":{"type":"adaptive"}`, `"model":"mock-echo"`} {
		if !strings.Contains(strings.ReplaceAll(asked, `": `, `":`), kept) {
			t.Errorf("%s is missing in %s", kept, asked)
		}
	}
	if headers["Anthropic-Beta"] != "one-2026-01-01,two-2026-02-02" || headers["Anthropic-Version"] != "2023-06-01" {
		t.Errorf("the headers of the format did not go on: %v", headers)
	}
	if _, isThere := headers["Anthropic-Workspace-Id"]; isThere {
		t.Error("a caller can choose who pays at the provider")
	}

	text := ""
	for line := range strings.Lines(answer) {
		var event struct {
			Delta struct {
				Text string `json:"text"`
			} `json:"delta"`
		}
		if data, isData := strings.CutPrefix(line, "data: "); isData && json.Unmarshal([]byte(data), &event) == nil {
			text += event.Delta.Text
		}
	}
	if text != "Call 98765 43210 today" {
		t.Errorf("the caller read %q", text)
	}
	for _, expected := range []string{`"type":"signature_delta"`, "event: ping", "event: message_stop"} {
		if !strings.Contains(answer, expected) {
			t.Errorf("%s did not arrive", expected)
		}
	}
	eventually(t, "the answer is on the bill", func() bool { return len(platform.usage()) == 1 })
	for _, record := range platform.usage() {
		if record.InputTokens != 1003 || record.IsEstimated { // 3 words and 1,000 tokens from the provider's cache
			t.Errorf("got the record %+v", record)
		}
	}
}

func TestAWholeMessageFromClaude(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-echo")
	status, _, answer := platform.sendMessage("/v1/messages", newKey("first"), "claude/mock-echo", false)
	var message struct {
		Content []struct{ Type, Text, Signature string }
		Usage   struct {
			CacheRead int `json:"cache_read_input_tokens"`
		}
	}
	if err := json.Unmarshal([]byte(answer), &message); err != nil || status != http.StatusOK || len(message.Content) != 2 {
		t.Fatalf("got %d %s", status, answer)
	}
	if message.Content[0].Signature == "" || message.Content[1].Text != "Call 98765 43210 today" || message.Usage.CacheRead != 1000 {
		t.Errorf("got %+v", message)
	}
}

func TestClaudeCodeReachesAnotherProvider(t *testing.T) {
	platform := startWithClaude(t, "groq/mock-tool-call")
	status, _, answer := platform.sendMessage("/v1/messages", newKey("first"), "groq/mock-tool-call", true)
	if status != http.StatusOK || !strings.Contains(answer, `"stop_reason":"tool_use"`) || !strings.Contains(answer, `"name":"get_order"`) || !strings.Contains(answer, "event: message_stop") {
		t.Errorf("got %d %s", status, answer)
	}
}

func TestAnOpenAICallerReachesClaude(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-echo")
	status, answer := platform.send(`{"model": "claude/mock-echo", "messages": [{"role": "user", "content": "Call 98765 43210 today"}]}`)
	var completion struct {
		Choices []struct {
			Message struct{ Content string }
		}
	}
	if err := json.Unmarshal([]byte(answer), &completion); err != nil || status != http.StatusOK || completion.Choices[0].Message.Content != "Call 98765 43210 today" {
		t.Errorf("got %d %s", status, answer)
	}
}

func TestTheNextModelAnswersForClaude(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-error-500", "groq/mock-ok")
	status, header, answer := platform.sendMessage("/v1/messages", newKey("first"), "auto", false)
	if status != http.StatusOK || header.Get("X-Tomato-Model") != "groq/mock-ok" || !strings.Contains(answer, mockAnswer) {
		t.Errorf("got %d %s", status, answer)
	}
}

// Claude Code asks again without a field if it recognises the provider's words.
func TestARefusalKeepsTheWordsOfTheProvider(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-refuses")
	status, _, answer := platform.sendMessage("/v1/messages", newKey("first"), "claude/mock-refuses", true)
	if status != http.StatusBadRequest || !strings.Contains(answer, `{"type":"invalid_request_error","message":"context_management: Extra inputs are not permitted"}`) {
		t.Errorf("got %d %s", status, answer)
	}
}

func TestTokensAreCounted(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-ok", "groq/mock-ok")
	status, _, answer := platform.sendMessage("/v1/messages/count_tokens", newKey("first"), "claude/mock-ok", false)
	if status != http.StatusOK || answer != `{"input_tokens":3}` {
		t.Errorf("got %d %s", status, answer)
	}
	if _, asked := platform.lastAsked(); strings.Contains(asked, "98765") {
		t.Error("the phone number left the house")
	}
	if status, _, answer := platform.sendMessage("/v1/messages/count_tokens", newKey("first"), "groq/mock-ok", false); status != http.StatusNotFound {
		t.Errorf("a provider that cannot count: got %d %s", status, answer)
	}
}

// A model that only another team may use stays closed at the new addresses too.
func TestTheNewAddressesKnowTheAccessList(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-ok", "claude/mock-echo")
	platform.change(func(document *config.Document) {
		closed := document.Everyone[1]
		document.Everyone = append(document.Everyone[:1:1], document.Everyone[2:]...)
		document.Access[0].Things = []config.ThingDocument{{NameDocument: closed}} // it may be known, and not be used
		document.Version = "closed"
	})
	key := newKey("first")
	platform.stopGateway()
	platform.startGateway()
	platform.waitUntilReady()
	for _, path := range []string{"/v1/messages", "/v1/messages/count_tokens"} {
		status, _, answer := platform.sendMessage(path, key, "claude/mock-echo", false)
		if status != http.StatusForbidden || !strings.Contains(answer, "permission_error") {
			t.Errorf("%s: got %d %s", path, status, answer)
		}
		if status, _, answer := platform.sendMessage(path, newKey("wrong"), "claude/mock-ok", false); status != http.StatusUnauthorized || !strings.Contains(answer, "authentication_error") {
			t.Errorf("%s with a wrong key: got %d %s", path, status, answer)
		}
	}
	if platform.mockCalls.Load() != 0 {
		t.Error("the provider was asked")
	}
}
