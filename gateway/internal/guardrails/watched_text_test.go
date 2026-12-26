package guardrails

import (
	"encoding/json/jsontext"
	"errors"
	"io"
	"slices"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestWhereASentenceEnds(t *testing.T) {
	words := strings.Repeat("word ", longSentence/5)
	key := "-----BEGIN PRIVATE KEY-----\nMIIE\n"
	for name, testCase := range map[string]struct{ ready, waits string }{
		"nothing yet":                 {"", ""},
		"half a sentence":             {"", "The refund is"},
		"a dot inside a number":       {"", "It costs ₹4.50"},
		"a full stop":                 {"Yes. ", "It"},
		"a call":                      {"Yes! ", "It"},
		"a question":                  {"Yes? ", "It"},
		"in Hindi":                    {"हाँ। ", "यह"},
		"a new line":                  {"- one\n", "- tw"},
		"the last end counts":         {"One! Two. ", "Th"},
		"also if it is another sign":  {"One. Two! ", "Th"},
		"also if it is a new line":    {"One. Two\n", "Th"},
		"a long one, not long enough": {"", words},
		"a long one":                  {words, "a"},
		"too long to be a key":        {strings.Repeat("a", longestWait+1), ""},
		"perhaps a key":               {"", strings.Repeat("a", longestWait)},
		"half a private key":          {"Here. ", "is " + key},
		"only half a private key":     {"", key},
		"a whole private key":         {key + "-----END PRIVATE KEY-----\n", "Th"},
	} {
		if end := endOfSentence(testCase.ready + testCase.waits); end != len(testCase.ready) {
			t.Errorf("%s: the sentence ends at %d and not at %d", name, end, len(testCase.ready))
		}
	}
}

// pieces that a judge has read, and what it says about them.
type pretendJudge struct {
	read    []Piece
	forbids string
}

var errForbidden = errors.New("forbidden")

func (judge *pretendJudge) judge(piece Piece) (string, error) {
	judge.read = append(judge.read, piece)
	if judge.forbids != "" && strings.Contains(piece.Text, judge.forbids) {
		return "", errForbidden
	}
	return strings.ReplaceAll(piece.Text, "tea", "[REMOVED]"), nil
}

func TestAnAnswerIsJudgedSentenceBySentence(t *testing.T) {
	judge := &pretendJudge{}
	chunks := []chat.Chunk{
		say(0, "One. Tw"), say(0, "ö. Thr"), callTool(0, `{"a": "te`), say(1, "Other"), callTool(0, `a"}`), say(0, "ee tea"), finish(0), finish(1),
	}
	got := listen(JudgeStream(&pieces{chunks: chunks, ending: io.EOF}, judge.judge))

	if got.ending != io.EOF || got.content != [2]string{"One. Twö. Three [REMOVED]", "Other"} || got.arguments[0] != `{"a":"[REMOVED]"}` {
		t.Errorf("the caller got %+v", got)
	}
	// Before counts letters and not bytes, and each choice for itself.
	expected := []Piece{
		{Place: InAnswer, Text: "One. "},
		{Place: InAnswer, Text: "Twö. ", Before: 5},
		{Place: InAnswer, Text: "Three tea", Before: 10},
		{Place: BeforeTool, Text: "a"}, // the names of fields too: a model can write anything there
		{Place: BeforeTool, Text: "tea"},
		{Place: BeforeTool, Text: `{"a":"[REMOVED]"}`, IsRaw: true},
		{Place: InAnswer, Text: "Other"},
	}
	for _, piece := range expected {
		if !slices.Contains(judge.read, piece) {
			t.Errorf("nobody judged %+v, but %+v", piece, judge.read)
		}
	}
	if len(judge.read) != len(expected) {
		t.Errorf("%d pieces were judged: %+v", len(judge.read), judge.read)
	}
}

func TestAForbiddenSentenceEndsTheAnswer(t *testing.T) {
	judge := &pretendJudge{forbids: "bomb"}
	chunks := []chat.Chunk{say(0, "Sure. "), say(0, "A bomb"), say(0, " is. More. "), finish(0)}
	got := listen(JudgeStream(&pieces{chunks: chunks, ending: io.EOF}, judge.judge))
	if got.content[0] != "Sure. " || got.ending != errForbidden {
		t.Errorf("the caller got %q, and then %v", got.content[0], got.ending)
	}
}

func TestAWholeAnswerIsJudged(t *testing.T) {
	answer := func(content, reasoning, arguments string) chat.Completion {
		message := chat.AnswerMessage{Content: &content, Reasoning: reasoning}
		message.ToolCalls = []chat.ToolCall{{Function: chat.CalledFunction{Arguments: arguments}}}
		return chat.Completion{Choices: []chat.Choice{{Message: message}}}
	}

	judge := &pretendJudge{}
	changed, err := JudgeAnswer(answer("Some tea", "", `{"a": "tea"}`), judge.judge)
	message := changed.Choices[0].Message
	if err != nil || *message.Content != "Some [REMOVED]" || message.ToolCalls[0].Function.Arguments != `{"a":"[REMOVED]"}` {
		t.Errorf("got %+v and %v", message, err)
	}
	if len(judge.read) != 4 { // the content, both texts in the arguments, and these as a whole. An empty text is nothing to judge
		t.Errorf("judged were %+v", judge.read)
	}

	judge = &pretendJudge{forbids: "bomb"}
	if _, err := JudgeAnswer(answer("A bomb", "and more", `{}`), judge.judge); err != errForbidden || len(judge.read) != 1 {
		t.Errorf("got %v after %+v", err, judge.read)
	}
}

func TestWhatAToolGetsIsJudged(t *testing.T) {
	for _, testCase := range []struct {
		arguments, forbids, expected string
		read                         int
	}{
		{`{ "a": "milk" }`, "", `{ "a": "milk" }`, 3}, // as it came
		{`{"a": "tea", "b": ["tea"]}`, "", `{"a":"[REMOVED]","b":["[REMOVED]"]}`, 5},
		{`{"a": "one", "b": "two"}`, "one", "", 2},
		{`{"password": "hunter2"}`, `"password":"hunter2"`, "", 3}, // only the whole shows it
		{`no JSON with tea`, "", "no JSON with [REMOVED]", 1},
	} {
		judge := &pretendJudge{forbids: testCase.forbids}
		got, err := judgeArguments(testCase.arguments, judge.judge)
		if got != testCase.expected || (err != nil) != (testCase.forbids != "") || len(judge.read) != testCase.read {
			t.Errorf("%s: got %q and %v after %+v", testCase.arguments, got, err, judge.read)
		}
	}
}

func TestWhichChecksReadWhatAToolGets(t *testing.T) {
	inside, whole := Piece{Place: BeforeTool}, Piece{Place: BeforeTool, IsRaw: true}
	for kind, readsWhole := range map[CheckKind]bool{Secrets: true, Length: true, SQL: false, Words: false} {
		check := &Check{Kind: kind}
		if check.Suits(whole) != readsWhole || check.Suits(inside) == readsWhole || !check.Suits(Piece{Place: InAnswer}) {
			t.Errorf("%s reads the whole: %t, the texts in it: %t", kind, check.Suits(whole), check.Suits(inside))
		}
	}
}

func TestWhoWroteTheTextsOfARequest(t *testing.T) {
	request := readRequest(t, `{"model": "auto", "messages": [
		{"role": "system", "content": "Be kind."}, {"role": "user", "content": "Where is it?"},
		{"role": "assistant", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "find", "arguments": "{}"}}]},
		{"role": "tool", "tool_call_id": "1", "content": "On its way"}]}`)
	texts, err := TextsOf(request)
	if err != nil || !slices.Equal(texts.Users, []string{"Where is it?"}) || !slices.Equal(texts.Tools, []string{"On its way"}) {
		t.Errorf("got %+v and %v", texts, err)
	}
	for _, text := range []string{"Be kind.", "Where is it?", "On its way"} {
		if !slices.Contains(texts.All, text) {
			t.Errorf("%q is missing in %q", text, texts.All)
		}
	}
	call := chat.Request{Call: &chat.Call{Rest: "to/%2B91", Query: "q=a+b", Body: []byte(`{"text": "hello"}`)}}
	if texts, err := TextsOf(call); err != nil || !slices.Equal(texts.All, []string{"to/+91", "q=a b", "text", "hello"}) || texts.Users != nil {
		t.Errorf("of a call: got %+v and %v", texts, err)
	}
	for name, body := range map[string][]byte{"a picture": {0xff, 0xd8}, "with a zero in it": []byte("a\x00b")} {
		picture := chat.Request{Call: &chat.Call{Rest: "100%", Body: body}} // and an address that cannot be read stays as it is
		if texts, err := TextsOf(picture); err != nil || slices.ContainsFunc(texts.All, func(text string) bool { return text != "100%" && text != "" }) {
			t.Errorf("%s: got %+v and %v", name, texts, err)
		}
	}
}

func TestValuesAreRemovedEverywhere(t *testing.T) {
	var removal Removal
	if !removal.IsEmpty() || string(removal.FromJSON(jsontext.Value(`{ "a": "b" }`))) != `{ "a": "b" }` {
		t.Error("nothing was to be removed")
	}
	removal.Add("", "[NOTHING]")
	if !removal.IsEmpty() {
		t.Error("an empty value stands everywhere")
	}
	removal.Add("basil", "[SHORT]")
	removal.Add("Project basil", "[LONG]")
	removal.Add("basil", "[AGAIN]")
	if got := removal.From("Project basil, and basil"); got != "[LONG], and [SHORT]" || removal.IsEmpty() {
		t.Errorf("got %q", got)
	}
	if got := removal.FromJSON(jsontext.Value(`{"a":"basil"}`)); string(got) != `{"a":"[SHORT]"}` {
		t.Errorf("got %s", got)
	}
	if got := removal.FromJSON(nil); got != nil {
		t.Errorf("got %s from nothing", got)
	}
}

func TestATraceNeverHasASecret(t *testing.T) {
	clean := WithoutSecrets(readRequest(t, userSays(`"use sk-proj-abcdefghij0123456789 now"`)))
	texts, err := TextsOf(clean)
	if err != nil || !slices.Equal(texts.Users, []string{"use [SECRET] now"}) {
		t.Errorf("got %+v and %v", texts, err)
	}
}
