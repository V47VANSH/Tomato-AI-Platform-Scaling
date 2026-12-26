package cache

import (
	"strings"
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

func TestOnlyOrdinaryQuestionsAreForTheCache(t *testing.T) {
	const more = `"messages": [{"role": "user", "content": "Open?"}]}`
	possible := func(body string, change func(request *chat.Request)) bool {
		t.Helper()
		request, problem := chat.ReadRequest([]byte(body))
		if problem != nil {
			t.Fatal(problem)
		}
		change(&request)
		_, isPossible := ReadQuestion("team", request, Setting{})
		return isPossible
	}
	for name, change := range map[string]func(request *chat.Request){
		"another task":             func(request *chat.Request) { request.Task = chat.Embedding },
		"a call of a web service":  func(request *chat.Request) { request.Call = &chat.Call{} },
		"the format of Anthropic":  func(request *chat.Request) { request.Original = &chat.Original{} },
		"with tools":               func(request *chat.Request) { request.Tools = append(request.Tools, []byte("{}")) },
		"without messages":         func(request *chat.Request) { request.Messages = nil },
		"unreadable other fields":  func(request *chat.Request) { request.Unknown = []byte("[]") },
		"the result of a function": func(request *chat.Request) { request.Messages[0].Role = "function" },
		"an empty text":            func(request *chat.Request) { request.Messages[0].Content = []byte(`""`) },
		"a part that is none": func(request *chat.Request) {
			request.Messages[0].Content = []byte(`[{"type":"text","text":"Open?"},5]`)
		},
		"no parts": func(request *chat.Request) { request.Messages[0].Content = []byte(`[]`) },
		"a text and then a number": func(request *chat.Request) {
			request.Messages[0].Content = []byte(`[{"type":"text","text":"Open?"}, 5]`)
		},
		"a text and then something else": func(request *chat.Request) {
			request.Messages[0].Content = []byte(`[{"type":"text","text":"Open?"},{"type":"text","text":5}]`)
		},
		"a text and then a picture": func(request *chat.Request) {
			request.Messages[0].Content = []byte(`[{"type":"text","text":"Open?"},{"type":"image_url"}]`)
		},
	} {
		if possible(`{"model": "auto", `+more, change) {
			t.Errorf("%s: it is possible", name)
		}
	}
	nothing := func(*chat.Request) {}
	for fields, expected := range map[string]bool{
		"": true, `"temperature": 0, `: true, `"temperature": 0.3, `: true, `"temperature": 0.31, `: false, `"top_p": 0.5, `: true, `"n": 2, `: false,
	} {
		if possible(`{"model": "auto", `+fields+more, nothing) != expected {
			t.Errorf("%s: it should be %t", fields, expected)
		}
	}
}

func TestInALongTextOnlyTheSameTextCounts(t *testing.T) {
	for _, test := range []struct {
		text     string
		expected bool
	}{
		{strings.Repeat("word ", longestQuestion), false}, {strings.Repeat("word ", longestQuestion+1), true},
		{`Open?\n`, false}, {`Open\nor closed?`, true}, {"???", true},
	} {
		question, isPossible := read(t, `{"model": "auto", "messages": [{"role": "user", "content": "`+test.text+`"}]}`, Setting{})
		if !isPossible || question.isOnlySame != test.expected {
			t.Errorf("%.20q: got %t", test.text, question.isOnlySame)
		}
	}
}
