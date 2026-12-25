package gateway_test

import (
	"io"
	"net/http"
	"strings"
	"testing"
)

// Callers who speak OpenAI's newer format. tests/contract/test_responses.py checks it with OpenAI's own library.

func (platform *platform) sendResponse(key, body string) (status int, answer string) {
	platform.t.Helper()
	request, err := http.NewRequestWithContext(platform.t.Context(), http.MethodPost, "http://"+platform.address+"/v1/responses", strings.NewReader(body))
	if err != nil {
		platform.t.Fatal(err)
	}
	request.Header.Set("Authorization", "Bearer "+key)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	text, err := io.ReadAll(response.Body)
	if err != nil {
		platform.t.Fatal(err)
	}
	return response.StatusCode, string(text)
}

func TestTheRulesHoldForTheNewerFormat(t *testing.T) {
	platform := startWithClaude(t, "claude/mock-echo", "groq/mock-echo")
	for _, model := range []string{"claude/mock-echo", "groq/mock-echo"} {
		for _, stream := range []string{"true", "false"} {
			status, answer := platform.sendResponse(newKey("first"), `{"model": "`+model+`", "stream": `+stream+`, "input": "Call 98765 43210 today"}`)
			if status != http.StatusOK || !strings.Contains(answer, "Call 98765 43210 today") {
				t.Errorf("%s, stream %s: got %d %s", model, stream, status, answer)
			}
			if _, asked := platform.lastAsked(); strings.Contains(asked, "98765") {
				t.Errorf("the phone number left the house: %s", asked)
			}
		}
	}
	if records := platform.usage(); len(records) != 4 {
		t.Errorf("%d of 4 answers are on the bill", len(records))
	}

	if status, answer := platform.sendResponse("tmt_"+strings.Repeat("0", 43), `{"model": "auto", "input": "hi"}`); status != http.StatusUnauthorized {
		t.Errorf("a stranger got %d %s", status, answer)
	}
}
