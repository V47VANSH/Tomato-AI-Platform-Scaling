package pipeline

import (
	"encoding/json/v2"
	"io"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// says replaces what the user of a question says.
func (question Question) says(text string) Question {
	question.Request.Messages = []chat.Message{say("user", text)}
	return question
}

// sent returns everything that providers got, as text.
func (world *world) sent() string {
	world.t.Helper()
	text, err := json.Marshal(world.providers.got)
	if err != nil {
		world.t.Fatal(err)
	}
	return string(text)
}

// readAll returns the text of a stream and its token count.
func readAll(t *testing.T, stream interface {
	Next() (chat.Chunk, error)
	Close()
}) (string, *chat.Usage) {
	t.Helper()
	defer stream.Close()
	var text strings.Builder
	var usage *chat.Usage
	for {
		chunk, err := stream.Next()
		if err == io.EOF {
			return text.String(), usage
		}
		if err != nil {
			t.Fatal(err)
		}
		for _, choice := range chunk.Choices {
			if choice.Delta.Content != nil {
				text.WriteString(*choice.Delta.Content)
			}
		}
		if chunk.Usage != nil {
			usage = chunk.Usage
		}
	}
}

func TestAProviderNeverSeesPersonalDataAndTheCallerDoes(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for _, isStream := range []bool{false, true} {
			world := newWorld(t)
			world.says("a", behaviour{says: "I will call [PHONE_1] now."})
			question := world.question("team", "auto").says("My number is 98765 43210.")
			question.Request.Stream = isStream
			answer, problem := world.ask(question)
			if problem != nil {
				t.Fatal(problem)
			}
			text := ""
			if isStream {
				text, _ = readAll(t, answer.Stream)
			} else {
				text = *answer.Whole.Choices[0].Message.Content
			}
			if text != "I will call 98765 43210 now." {
				t.Errorf("the caller sees %q", text)
			}
			if sent := world.sent(); strings.Contains(sent, "43210") || !strings.Contains(sent, "[PHONE_1]") {
				t.Errorf("the provider sees %s", sent)
			}
			if answer.Findings.PersonalData[guardrails.Phone] != 1 {
				t.Errorf("we found %+v", answer.Findings)
			}
		}
	})
}

func TestARequestThatMustNotLeave(t *testing.T) {
	cases := []struct {
		name, mode, says, format string
		code, words              string
		findings                 Findings
	}{
		{"a blocked topic", "redact", "Who wins? I love politics", "", chat.CodeBlockedTopic, `"politics"`, Findings{BlockedTopic: "politics"}},
		{"personal data in a strict team", "block", "98765 43210, a@example.com, b@example.com", "", chat.CodeInvalidRequest, "Found: email, phone.",
			Findings{PersonalData: map[guardrails.Kind]int{guardrails.Phone: 1, guardrails.Email: 2}}},
		{"a schema that is wrong itself", "redact", "hi", `{"type":"json_schema"}`, chat.CodeInvalidRequest, "is missing", Findings{PersonalData: map[guardrails.Kind]int{}}},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			world := newWorld(t)
			world.document.Teams[0].BlockedTopics = []string{"politics"}
			world.document.Teams[0].PIIMode = testCase.mode
			answer, problem := world.ask(world.question("team", "auto").says(testCase.says).demands(t, testCase.format))
			if problem == nil || problem.Status != http.StatusBadRequest || problem.Code != testCase.code || !strings.Contains(problem.Message, testCase.words) {
				t.Fatalf("got %+v", problem)
			}
			if strings.Contains(problem.Message, "43210") {
				t.Errorf("the message repeats the number: %s", problem.Message)
			}
			if answer.Findings.BlockedTopic != testCase.findings.BlockedTopic || len(answer.Findings.PersonalData) != len(testCase.findings.PersonalData) {
				t.Errorf("found %+v", answer.Findings)
			}
			if len(world.limiter.estimates) != 0 || len(world.providers.asked) != 0 {
				t.Error("it went on")
			}
		})
	}
}

func TestAStrictTeamMaySendEverythingElse(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Teams[0].PIIMode = "block"
		if _, problem := world.ask(world.question("team", "auto")); problem != nil {
			t.Error(problem)
		}
	})
}
