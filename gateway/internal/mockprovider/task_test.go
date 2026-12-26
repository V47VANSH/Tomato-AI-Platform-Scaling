package mockprovider

import (
	"net/http/httptest"
	"slices"
	"strings"
	"testing"
)

func TestTextsWithTheSameWordsAreSimilar(t *testing.T) {
	refund, other := vectorOf("refund for cold pizza"), vectorOf("opening hours")
	same, half := similarity(refund, vectorOf("Pizza, cold: refund for!")), similarity(refund, vectorOf("refund for flowers"))
	if same < 0.7 || half <= similarity(refund, other) || half >= 0.99 {
		t.Errorf("got %f and %f", same, half)
	}
	if slices.Min(refund) < 0 {
		t.Errorf("a word counts less than nothing: %v", refund)
	}
	if length := similarity(refund, refund); length < 0.999 || length > 1.001 {
		t.Errorf("the length is %f", length)
	}
}

// Other tests expect the best document first, those that are equal in their order, and one token for each word.
func TestTheAnswersOfOtherModels(t *testing.T) {
	provider := NewServer(Settings{})
	type counted struct {
		Usage map[string]int `json:"usage"`
	}
	embedded := readAs[struct {
		counted
		Data []struct {
			Embedding []float32 `json:"embedding"`
		} `json:"data"`
	}](t, send(provider, "POST", "/v1/embeddings", `{"model": "m", "input": ["one two", "three"]}`))
	if len(embedded.Data) != 2 || len(embedded.Data[1].Embedding) != dimensions || embedded.Usage["prompt_tokens"] != 3 {
		t.Errorf("got %d vectors, %v", len(embedded.Data), embedded.Usage)
	}
	inText := readAs[struct {
		Data []struct {
			Embedding string `json:"embedding"`
		} `json:"data"`
	}](t, send(provider, "POST", "/v1/embeddings", `{"model": "m", "input": "one", "encoding_format": "base64"}`))
	if len(inText.Data) != 1 || inText.Data[0].Embedding == "" {
		t.Errorf("got %+v", inText)
	}
	ranked := readAs[struct {
		counted
		Results []struct {
			Index int `json:"index"`
		} `json:"results"`
	}](t, send(provider, "POST", "/v1/rerank", `{"model": "m", "query": "cold pizza", "documents": ["the sun", "the sun", "cold pizza", "cold soup"]}`))
	var order []int
	for _, result := range ranked.Results {
		order = append(order, result.Index)
	}
	if len(order) != 4 || order[0] != 2 || order[1] != 3 || order[2] != 0 || order[3] != 1 || ranked.Usage["total_tokens"] != 10 {
		t.Errorf("got %v, %v", order, ranked.Usage)
	}
}

func TestAMessageForAnthropic(t *testing.T) {
	ask := func(body string, version string) *httptest.ResponseRecorder {
		request := httptest.NewRequest("POST", "/v1/messages", strings.NewReader(body))
		if version != "" {
			request.Header.Set("Anthropic-Version", version)
		}
		answer := httptest.NewRecorder()
		NewServer(Settings{}).ServeHTTP(answer, request)
		return answer
	}
	const echo = `{"model": "mock-echo", "tools": [{"name": "find"}], "messages": [{"role": "user", "content": "0123456789"}]}`
	if text := ask(echo, "2023-06-01").Body.String(); strings.Count(text, "text_delta") != 2 || !strings.Contains(text, `"01234"`) || !strings.Contains(text, `"56789"`) || strings.Contains(text, "tool_use") {
		t.Errorf("got %s", text)
	}
	withoutTools := strings.ReplaceAll(strings.Replace(echo, `"tools": [{"name": "find"}], `, "", 1), "mock-echo", "mock-tool-call")
	if text := ask(withoutTools, "2023-06-01").Body.String(); strings.Contains(text, "tool_use") || !strings.Contains(text, "message_stop") {
		t.Errorf("without tools: %s", text)
	}
	for _, body := range []string{`{`, `{"model": "mock-ok", "messages": []}`} {
		if status := ask(body, "2023-06-01").Code; status != 400 {
			t.Errorf("%s: got %d", body, status)
		}
	}
	if status := ask(echo, "").Code; status != 400 {
		t.Errorf("without a version: got %d", status)
	}
}
