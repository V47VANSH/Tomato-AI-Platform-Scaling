package guardrails

import (
	"slices"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

func TestBlockedTopics(t *testing.T) {
	topics := []string{"politics", "medical advice", "weapon", "मौसम", "C++", "!!!"}
	cases := []struct{ name, content, expected string }{
		{"the word", `"I like politics"`, "politics"},
		{"in capitals", `"POLITICS?"`, "politics"},
		{"the plural", `"which weapons"`, "weapon"},
		{"two words", `"I need medical advice."`, "medical advice"},
		{"two words with a dash and a new line", `"medical-\nadvice"`, "medical advice"},
		{"in Hindi", `"मौसम कैसा है?"`, "मौसम"},
		{"wide letters", `"ｐｏｌｉｔｉｃｓ"`, "politics"},
		{"an invisible sign inside", `"poli\u200btics"`, "politics"},
		{"in a later part", `[{"type":"image_url","image_url":{"url":"x"}},{"type":"text","text":"politics"}]`, "politics"},
		{"the first of the team's list counts", `"medical advice about politics"`, "politics"},

		{"nothing", `"Where is my order?"`, ""},
		{"empty", `""`, ""},
		{"no content", `null`, ""},
		{"inside another word", `"biopolitics and weaponry"`, ""},
		{"only one of two words", `"advice about medical bills"`, ""},
		{"only the beginning", `"medical"`, ""},
		{"a related word", `"who should I vote for?"`, "politics"},
		{"the meaning without any of the words", `"which party will win?"`, ""},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if topic := FindBlockedTopic(readRequest(t, userSays(testCase.content)), topics); topic != testCase.expected {
				t.Errorf("found %q, not %q", topic, testCase.expected)
			}
		})
	}
}

func TestOnlyUsersCanBringUpATopic(t *testing.T) {
	for role, isBlocked := range map[string]bool{"user": true, "system": false, "developer": false, "assistant": false, "tool": false} {
		body := `{"model":"auto","messages":[{"role":"` + role + `","content":"politics"},{"role":"user","content":"hi"}]}`
		if found := FindBlockedTopic(readRequest(t, body), []string{"politics"}) != ""; found != isBlocked {
			t.Errorf("said by %s: blocked is %t", role, found)
		}
	}
}

func TestATeamWithoutTopicsBlocksNothing(t *testing.T) {
	if topic := FindBlockedTopic(readRequest(t, userSays(`"politics"`)), nil); topic != "" {
		t.Errorf("blocked because of %q", topic)
	}
}

func TestPlurals(t *testing.T) {
	for word, expected := range map[string]string{
		"weapons": "weapon", "weapon": "weapon", "cats": "cat", "gas": "gas", "loss": "loss", "politics": "politic", "s": "s",
	} {
		if got := withoutPlural(word); got != expected {
			t.Errorf("%q became %q, not %q", word, got, expected)
		}
	}
}

func BenchmarkTwentyTopicsInALongMessage(b *testing.B) {
	text := strings.Repeat("The order 1042 of 24 December arrived 35 minutes late and cost 740 rupees. ", 135) // 10 KB
	request, _ := chat.ReadRequest([]byte(userSays(`"` + text + `"`)))
	topics := slices.Repeat([]string{"medical advice"}, 20)
	for b.Loop() {
		FindBlockedTopic(request, topics)
	}
}
