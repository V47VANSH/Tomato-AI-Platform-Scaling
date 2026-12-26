package cache

import (
	"encoding/json/v2"
	"os"
	"slices"
	"strings"
	"testing"
)

type pairs struct {
	Near [][2]string `json:"near"`
}

func readPairs(t *testing.T) (read pairs) {
	t.Helper()
	text, err := os.ReadFile("../../../tests/datasets/same-questions.json")
	if err == nil {
		err = json.Unmarshal(text, &read)
	}
	if err != nil {
		t.Fatal(err)
	}
	return read
}

// The permanent test against wrong answers: for none of these pairs, the words alone may say that both ask the same. For the
// model that decides about the others, see platform/services/embedder/tests/same_question.
func TestNearMissesNeverHaveTheSameWords(t *testing.T) {
	all := readPairs(t)
	for _, pair := range all.Near {
		if slices.Equal(meaningOf(pair[0]), meaningOf(pair[1])) {
			t.Errorf("%q and %q share %v", pair[0], pair[1], meaningOf(pair[0]))
		}
	}
	if len(all.Near) < 90 {
		t.Errorf("there are only %d pairs", len(all.Near))
	}
}

func TestWhatIsLeftOfAQuestion(t *testing.T) {
	for question, want := range map[string]string{
		"Hello, can you tell me what your refund policy is?": "what refund policy",
		"How do I reset my password?":                        "how reset password",
		"What is my balance?":                                "my balance",
		"What does plan A cost?":                             "what plan A cost",
		"What is vitamin a?":                                 "vitamin a",
		"A refund?":                                          "refund", "Which plan, A or B?": "which plan A or b", "Can I?": "can", "What is gas?": "gas", "Is 1990s music free?": "1990s music free",
		"Is -5 more than 50% of “C++”?":     "-5 more than 50% of c++",
		"What's the status of the address?": "status of address",
	} {
		if got := strings.Join(meaningOf(question), " "); got != want {
			t.Errorf("%s: got %q, expected %q", question, got, want)
		}
	}
}

func TestQuestionsAboutTheCaller(t *testing.T) {
	for question, want := range map[string]bool{
		"Where is my order?": true, "Was I charged twice?": true, "How much is my refund?": true, "मेरा रिफंड कहाँ है?": true,
		"How do I cancel my order?": false, "Can I pay with a card?": false, "What is your refund policy?": false,
		"मैं अपना पासवर्ड कैसे बदलूं?": false,
		"Is this mine?": true, "How long will my refund take?": true, "My order, how?": false, "I was there": false, "Will I like it?": true,
	} {
		if got := asksAboutCaller(question); got != want {
			t.Errorf("%s: got %v", question, got)
		}
	}
}
