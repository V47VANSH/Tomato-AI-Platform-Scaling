package cache

import (
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func read(t *testing.T, body string, setting Setting) (Question, bool) {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	return ReadQuestion("team", request, setting)
}

const plain = `{"model": "auto", "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": "Refund order 1042?"}]}`

func TestWhatMustBeTheSame(t *testing.T) {
	first, _ := read(t, plain, Setting{Route: "r"})
	for name, testCase := range map[string]struct {
		body    string
		setting Setting
		isSame  bool
	}{
		"other words":           {`{"model": "auto", "stream": true, "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": [{"type": "text", "text": "Please, order 1042: refund!"}]}]}`, Setting{Route: "r"}, true},
		"another number":        {`{"model": "auto", "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": "Refund order 1043?"}]}`, Setting{Route: "r"}, false},
		"other instructions":    {`{"model": "auto", "messages": [{"role": "system", "content": "Be long."}, {"role": "user", "content": "Refund order 1042?"}]}`, Setting{Route: "r"}, false},
		"another user":          {`{"model": "auto", "user": "5", "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": "Refund order 1042?"}]}`, Setting{Route: "r"}, false},
		"another name":          {`{"model": "fast", "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": "Refund order 1042?"}]}`, Setting{Route: "r"}, false},
		"another length":        {`{"model": "auto", "max_tokens": 5, "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": "Refund order 1042?"}]}`, Setting{Route: "r"}, false},
		"another route":         {plain, Setting{Route: "other"}, false},
		"more sensitive":        {plain, Setting{Route: "r", DataLevel: "confidential"}, false},
		"another policy counts": {plain, Setting{Route: "r", Policies: []string{"new"}}, false},
	} {
		other, isPossible := read(t, testCase.body, testCase.setting)
		if !isPossible || (other.place == first.place) != testCase.isSame {
			t.Errorf("%s: possible %v, the same place %v", name, isPossible, other.place == first.place)
		}
	}
}

func TestWhatIsNotForTheCache(t *testing.T) {
	for name, rest := range map[string]string{
		"a field we do not know": `"n": 3, "messages": [{"role": "user", "content": "Open?"}]`,
		"a picture":              `"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]`,
		"the result of a tool":   `"messages": [{"role": "tool", "content": "5"}, {"role": "user", "content": "Open?"}]`,
		"the last word is ours":  `"messages": [{"role": "assistant", "content": "Yes"}]`,
		"it is about the caller": `"messages": [{"role": "user", "content": "Where is my order?"}]`,
	} {
		if _, isPossible := read(t, `{"model": "auto", `+rest+`}`, Setting{}); isPossible {
			t.Errorf("%s: it is possible", name)
		}
	}
	if _, isPossible := read(t, `{"model": "auto", "user": "5", "messages": [{"role": "user", "content": "Where is my order?"}]}`, Setting{}); !isPossible {
		t.Error("with the name of the user, only they get it again")
	}
}
