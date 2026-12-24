package guardrails

import (
	_ "embed"
	"encoding/json/v2"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
)

// The questions of the measurement in tests/topics. "embed" puts the file into the test program.
//
//go:embed testdata/topic_questions.json
var topicQuestions []byte

func readQuestions(t *testing.T) (about map[string][]string, ordinary, close []string) {
	t.Helper()
	var all map[string]map[string][]string
	if err := json.Unmarshal(topicQuestions, &all); err != nil {
		t.Fatal(err)
	}
	about = all["chosen_on"]
	for topic, questions := range all["checked_on"] {
		about[topic] = questions
	}
	return about, all["harmless"]["ordinary"], all["harmless"]["close"]
}

func ask(t *testing.T, question string, topics ...string) string {
	t.Helper()
	text, err := json.Marshal(question)
	if err != nil {
		t.Fatal(err)
	}
	request := chat.Request{Messages: []chat.Message{{Role: "user", Content: text}}}
	return FindBlockedTopic(request, topics)
}

// The numbers in tests/topics/README.md. Nobody may make them worse without noticing.
func TestHowManyQuestionsRelatedWordsFind(t *testing.T) {
	about, ordinary, close := readQuestions(t)
	var topics []string
	found, all := 0, 0
	for topic, questions := range about {
		topics = append(topics, topic)
		for _, question := range questions {
			all++
			if ask(t, question, topic) != "" {
				found++
			} else {
				t.Logf("not found: %s: %s", topic, question)
			}
		}
	}
	t.Logf("%d of %d are found", found, all)
	if found < 53 {
		t.Errorf("only %d of %d are found", found, all)
	}
	for _, question := range append(ordinary, close...) {
		if topic := ask(t, question, topics...); topic != "" {
			t.Errorf("%q is blocked as %s", question, topic)
		}
	}
}

func TestEachWordOfASubjectIsFoundByEachOfItsNames(t *testing.T) {
	seen := map[string]bool{}
	for _, subject := range subjects {
		for _, name := range subject.names {
			if key := nameOf(splitWords(name)); seen[key] {
				t.Errorf("%q names two subjects", name)
			} else {
				seen[key] = true
			}
			for _, word := range subject.words {
				if ask(t, "Tell me: "+word+"!", name) != name {
					t.Errorf("%q does not belong to %q", word, name)
				}
			}
		}
	}
}

func TestATopicThatWeDoNotKnowHasOnlyItsName(t *testing.T) {
	if ask(t, "Who will win the election?", "cricket") != "" || ask(t, "Who will win at cricket?", "cricket") == "" {
		t.Error("an unknown topic is found by something else than its name")
	}
	if ask(t, "Who will win the election?", "POLITICAL  topic") == "" {
		t.Error("a name in another form is not recognised")
	}
}
