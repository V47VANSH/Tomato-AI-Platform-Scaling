package tasks

import (
	"encoding/json/jsontext"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestWhatIsRefused(t *testing.T) {
	for _, testCase := range []struct {
		task  chat.Task
		field string
		body  string
	}{
		{chat.Embedding, "", `[]`},
		{chat.Embedding, "", `null`},
		{chat.Embedding, "model", `{"input": "x"}`},
		{chat.Embedding, "model", `{"model": 7, "input": "x"}`},
		{chat.Embedding, "model", `{"model": "", "input": "x"}`},
		{chat.Embedding, "input", `{"model": "m"}`},
		{chat.Embedding, "input", `{"model": "m", "input": []}`},
		{chat.Embedding, "input", `{"model": "m", "input": ""}`},
		{chat.Embedding, "input", `{"model": "m", "input": [1, 2]}`}, // tokens, in which no guardrail can read
		{chat.Embedding, "input", `{"model": "m", "input": ["x", [1, 2]]}`},
		{chat.Rerank, "query", `{"model": "m", "documents": ["x"]}`},
		{chat.Rerank, "query", `{"model": "m", "query": ["x"], "documents": ["x"]}`},
		{chat.Rerank, "documents", `{"model": "m", "query": "x", "documents": "x"}`},
		{chat.Rerank, "top_n", `{"model": "m", "query": "x", "documents": ["x"], "top_n": 0}`},
		{chat.Rerank, "top_n", `{"model": "m", "query": "x", "documents": ["x"], "top_n": "all"}`},
		{chat.Moderation, "input", `{"model": "m", "input": null}`},
	} {
		if _, problem := ReadQuestion(testCase.task, []byte(testCase.body)); problem == nil || problem.Param != testCase.field {
			t.Errorf("%s: got %+v", testCase.body, problem)
		}
	}
}

func TestAQuestionGoesOnWithAllItsFields(t *testing.T) {
	request, problem := ReadQuestion(chat.Rerank, []byte(`{"model": "ours", "query": "q", "documents": ["a", {"text": "b"}], "top_n": 1, "truncation": true, "tomato": {}}`))
	if problem != nil {
		t.Fatal(problem)
	}
	request.Model = "theirs"
	if body := string(WriteQuestion(request)); body != `{"documents":["a",{"text":"b"}],"model":"theirs","query":"q","truncation":true}` {
		t.Errorf("sent %s", body)
	}
	if shown := Messages(request); len(shown) != 3 || string(shown[0].Content) != `"q"` || string(shown[2].Content) != `"{\"text\":\"b\"}"` {
		t.Errorf("the trace shows %v", shown)
	}
}

func TestAnswers(t *testing.T) {
	two := chat.Request{Task: chat.Embedding, Unknown: jsontext.Value(`{"input":["a","b"]}`)}
	best := chat.Request{Task: chat.Rerank, Unknown: jsontext.Value(`{"query":"q","documents":["a","b"],"top_n":1}`)}
	all := chat.Request{Task: chat.Rerank, Unknown: jsontext.Value(`{"query":"q","documents":["a","b"],"top_n":2}`)}
	noWish := chat.Request{Task: chat.Rerank, Unknown: jsontext.Value(`{"query":"q","documents":["a","b"],"top_n":null}`)}
	harm := chat.Request{Task: chat.Moderation, Unknown: jsontext.Value(`{"input":"a"}`)}
	for name, testCase := range map[string]struct {
		request  chat.Request
		body     string
		expected string // empty: the answer is broken
	}{
		"embeddings":        {two, `{"data":[{"embedding":[1]},{"embedding":[2]}],"usage":{"prompt_tokens":4,"total_tokens":4}}`, `{"data":[{"embedding":[1]},{"embedding":[2]}],"model":"ours","usage":{"prompt_tokens":4,"total_tokens":4}}`},
		"one is missing":    {two, `{"data":[{"embedding":[1]}]}`, ``},
		"no JSON":           {two, `<html>`, ``},
		"the best":          {best, `{"results":[{"index":1},{"index":0}],"usage":{"total_tokens":9}}`, `{"model":"ours","results":[{"index":1}],"usage":{"prompt_tokens":9,"total_tokens":9}}`},
		"Voyage's name":     {best, `{"data":[{"index":1},{"index":0}],"usage":{"total_tokens":9}}`, `{"model":"ours","results":[{"index":1}],"usage":{"prompt_tokens":9,"total_tokens":9}}`},
		"both names":        {best, `{"data":[{"index":0}],"results":[{"index":1}]}`, `{"data":[{"index":0}],"model":"ours","results":[{"index":1}],"usage":{"prompt_tokens":0,"total_tokens":0}}`},
		"all of them":       {all, `{"results":[{"index":1},{"index":0}]}`, `{"model":"ours","results":[{"index":1},{"index":0}],"usage":{"prompt_tokens":0,"total_tokens":0}}`},
		"no wish":           {noWish, `{"results":[{"index":1},{"index":0}]}`, `{"model":"ours","results":[{"index":1},{"index":0}],"usage":{"prompt_tokens":0,"total_tokens":0}}`},
		"nothing is sorted": {best, `{"results":[]}`, ``},
		"harmful":           {harm, `{"model":"theirs","results":[{"flagged":true}]}`, `{"model":"ours","results":[{"flagged":true}]}`},
		"no judgement":      {harm, `{"results":null}`, ``},
	} {
		answer, err := ReadAnswer(testCase.request, []byte(testCase.body))
		if (err != nil) != (testCase.expected == "") {
			t.Errorf("%s: %v", name, err)
			continue
		}
		if err != nil {
			continue
		}
		if written := string(WriteAnswer(testCase.request.Task, answer, "ours")); written != testCase.expected {
			t.Errorf("%s: got %s", name, written)
		}
		if summary := *answer.Choices[0].Message.Content; summary == "" || strings.Contains(summary, "embedding\"") {
			t.Errorf("%s: the trace shows %q", name, summary)
		}
	}
}
