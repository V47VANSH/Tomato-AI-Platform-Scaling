package pipeline

import (
	"net/http"
	"strings"
	"testing"
	"testing/synctest"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// demands sets the field "response_format".
func (question Question) demands(t *testing.T, format string) Question {
	t.Helper()
	if format == "" {
		return question
	}
	request, problem := chat.ReadRequest([]byte(`{"model":"x","messages":[{"role":"user","content":"x"}],"response_format":` + format + `}`))
	if problem != nil {
		t.Fatal(problem)
	}
	question.Request.ResponseFormat = request.ResponseFormat
	return question
}

const callSchema = `{"type":"json_schema","json_schema":{"schema":{"type":"object","required":["phone"],"properties":{"phone":{"type":"string","pattern":"^[0-9 ]+$"}}}}}`

func TestAnswersThatMustFollowASchema(t *testing.T) {
	right, wrong := behaviour{says: `{"phone": "[PHONE_1]"}`}, behaviour{says: `{"number": "[PHONE_1]"}`}
	const restored = `{"phone": "98765 43210"}`
	cases := []struct {
		name     string
		script   []behaviour
		repairs  bool // the team wants it
		asked    string
		expected string // the answer, or words of the refusal
		status   int
		calls    int // that are paid
	}{
		{"right at once", []behaviour{right}, true, "a", restored, 0, 1},
		{"right after one repair", []behaviour{wrong, right}, true, "a a", restored, 0, 2},
		{"wrong after one repair", []behaviour{wrong, wrong}, true, "a a", "also after one repair: at /: missing property 'phone'", 422, 2},
		{"the team wants no repair", []behaviour{wrong, right}, false, "a", "does not follow your JSON schema: at /: missing", 422, 1},
		{"the repair is not answered", []behaviour{wrong, fails(providers.TooSlow)}, true, "a a", "could not be repaired: at /: missing", 422, 1},
		{"the repair breaks off", []behaviour{wrong, {breaksOff: true}, {breaksOff: true}}, true, "a a a", "could not be repaired", 422, 1},
		{"the caller leaves during the repair", []behaviour{wrong, fails(providers.CallerLeft)}, true, "a a", "hung up", StatusCallerLeft, 1},
		{"a tool is called", []behaviour{{calls: `{"x": 1}`}}, true, "a", "", 0, 1},
	}
	for _, testCase := range cases {
		for _, isStream := range []bool{false, true} {
			t.Run(testCase.name, func(t *testing.T) {
				synctest.Test(t, func(t *testing.T) {
					world := newWorld(t)
					world.expensive()
					world.document.Teams[0].SchemaRepair = testCase.repairs
					world.says("a", testCase.script...)
					question := world.question("team", "auto").says("My number is 98765 43210").demands(t, callSchema)
					question.Request.Stream = isStream
					answer, problem := world.ask(question)
					if asked := world.asked(); asked != testCase.asked {
						t.Errorf("asked %q", asked)
					}
					if strings.Contains(world.sent(), "43210") {
						t.Error("the provider saw the number")
					}
					if testCase.status != 0 {
						if problem == nil || problem.Status != testCase.status || !strings.Contains(problem.Message, testCase.expected) || answer.Stream != nil || answer.Whole != nil {
							t.Errorf("got %+v", problem)
						}
					} else if problem != nil {
						t.Fatal(problem)
					} else {
						world.expectText(answer, isStream, testCase.expected, 7*testCase.calls)
						answer.Finish(t.Context())
					}
					if record := world.onlyRecord(); record.InputTokens != 5*testCase.calls || record.OutputTokens != 2*testCase.calls || record.ModelID != "model a" {
						t.Errorf("paid for %+v", record)
					}
				})
			})
		}
	}
}

func (world *world) expectText(answer Answer, isStream bool, expected string, tokens int) {
	world.t.Helper()
	var text string
	var usage *chat.Usage
	if isStream {
		text, usage = readAll(world.t, answer.Stream)
	} else {
		usage = &answer.Whole.Usage
		if content := answer.Whole.Choices[0].Message.Content; content != nil {
			text = *content
		}
	}
	if text != expected || usage == nil || usage.TotalTokens != tokens {
		world.t.Errorf("got %q with %+v", text, usage)
	}
}

func TestWhatTheModelIsToldForARepair(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Teams[0].SchemaRepair = true
		// The second number is not from the caller. The model made it up, and it must not leave again either.
		world.says("a", behaviour{says: `{"phone": "call [PHONE_1] or 91234 56789"}`}, behaviour{says: `{"phone": "1"}`})
		answer, problem := world.ask(world.question("team", "auto").says("My number is 98765 43210").demands(t, callSchema))
		if problem != nil || answer.Findings.Repairs != 1 {
			t.Fatalf("got %+v and %v", answer.Findings, problem)
		}
		messages := world.providers.got[1].Messages
		if len(messages) != 3 || messages[1].Role != "assistant" || messages[2].Role != "user" {
			t.Fatalf("got %+v", messages)
		}
		if said := string(messages[1].Content); said != `"{\"phone\": \"call [PHONE_1] or [PHONE_2]\"}"` {
			t.Errorf("its own answer: %s", said)
		}
		if told := string(messages[2].Content); !strings.Contains(told, "/phone") || !strings.Contains(told, "[PHONE_1] or [PHONE_2]") || strings.Contains(told, "43210") || strings.Contains(told, "56789") {
			t.Errorf("the problems: %s", told)
		}
		if len(world.providers.got[0].Messages) != 1 {
			t.Error("the first question was changed")
		}
	})
}

func TestNoRepairBeginsAfterThirtySeconds(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Teams[0].SchemaRepair = true
		world.says("a", behaviour{says: "no JSON", firstWord: latestStart})
		if _, problem := world.ask(world.question("team", "auto").demands(t, `{"type":"json_object"}`)); problem == nil || problem.Status != http.StatusUnprocessableEntity {
			t.Errorf("got %+v", problem)
		}
		if asked := world.asked(); asked != "a" {
			t.Errorf("asked %q", asked)
		}
	})
}

func TestASchemaThatTakesTooLong(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		doubling := `{"type":"json_schema","json_schema":{"schema":{"allOf":[{"properties":{"c":{"$ref":"#"}}},{"properties":{"c":{"$ref":"#"}}}]}}}`
		world.says("a", behaviour{says: strings.Repeat(`{"c":`, 40) + "1" + strings.Repeat("}", 40)})
		if _, problem := world.ask(world.question("team", "auto").demands(t, doubling)); problem == nil || problem.Status != http.StatusBadRequest {
			t.Errorf("got %+v", problem)
		}
	})
}

func TestAReplayedAnswerIsTheSame(t *testing.T) {
	text := "yes"
	whole := chat.Completion{ID: "1", Object: "chat.completion", Created: 5, Model: "a", Usage: chat.Usage{PromptTokens: 1, CompletionTokens: 2, TotalTokens: 3}, Choices: []chat.Choice{
		{Index: 0, FinishReason: "stop", Message: chat.AnswerMessage{Role: "assistant", Content: &text, Reasoning: "hm"}},
		{Index: 1, FinishReason: "tool_calls", Message: chat.AnswerMessage{Role: "assistant", ToolCalls: []chat.ToolCall{
			{ID: "x", Type: "function", Function: chat.CalledFunction{Name: "f", Arguments: "{}"}}, {ID: "y", Type: "function", Function: chat.CalledFunction{Name: "g", Arguments: "[]"}},
		}}},
	}}
	stream := replay(whole)
	defer stream.Close()
	again, err := providers.Collect(stream)
	if err != nil {
		t.Fatal(err)
	}
	first, second := again.Choices[0], again.Choices[1]
	if again.ID != "1" || again.Created != 5 || again.Model != "a" || again.Usage.TotalTokens != 3 || *first.Message.Content != "yes" || first.Message.Reasoning != "hm" || first.FinishReason != "stop" {
		t.Errorf("got %+v", again)
	}
	if calls := second.Message.ToolCalls; len(calls) != 2 || calls[0].ID != "x" || calls[1].Function.Name != "g" || second.FinishReason != "tool_calls" || second.Message.Content != nil {
		t.Errorf("got %+v", second)
	}
}
