package pipeline

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// outsider stands for a moderation model or a web service. It finds everything bad that says "attack".
type outsider struct {
	pretendProvider
	saysFine, saysBad string
	isSlow            bool
	fails             error
	got               []string
}

func (outsider *outsider) Work(ctx context.Context, request chat.Request) (chat.Completion, error) {
	if outsider.isSlow {
		<-ctx.Done()
		return chat.Completion{}, &providers.Failure{Kind: providers.TimedOut}
	}
	if outsider.fails != nil {
		return chat.Completion{}, outsider.fails
	}
	body := string(request.Unknown)
	if request.Call != nil {
		body = string(request.Call.Body)
	}
	outsider.got = append(outsider.got, body)
	says := outsider.saysFine
	if strings.Contains(body, "attack") {
		says = outsider.saysBad
	}
	if request.Call != nil {
		return chat.Completion{Reply: &chat.Reply{Status: 200, Body: []byte(says)}}, nil
	}
	return chat.Completion{Original: []byte(says), Usage: chat.Usage{PromptTokens: 4}}, nil
}

// addOutsider adds one more model with a policy that asks it.
func (world *world) addOutsider(kind string, outsider *outsider, policy config.PolicyDocument) *config.CheckDocument {
	modelKind, call := "moderation", "omni"
	if kind == "web" {
		modelKind, call = "service", "POST /check"
	}
	world.providers.outsider = outsider
	world.document.Providers = append(world.document.Providers, config.ProviderDocument{Name: "outside", DataLevel: "internal"})
	world.document.Models = append(world.document.Models, config.ModelDocument{ID: "outside", Name: "outside", Kind: modelKind, Provider: "outside", UpstreamName: call, CallPrice: 7})
	world.addPolicy(config.CheckDocument{Kind: kind, ModelID: "outside", IfItFails: "refuse"}, policy)
	return &world.document.GuardrailGroups[len(world.document.GuardrailGroups)-1].Checks[0]
}

func moderator() *outsider {
	return &outsider{saysFine: `{"results": [{"flagged": false}]}`, saysBad: `{"results": [{"flagged": true, "categories": {"violence": true}}]}`}
}

func service() *outsider {
	return &outsider{saysFine: `{"allowed": true}`, saysBad: `{"allowed": false}`}
}

func TestSomebodyElseChecksAQuestion(t *testing.T) {
	for kind, outsider := range map[string]*outsider{"harmful": moderator(), "web": service()} {
		t.Run(kind, func(t *testing.T) {
			world := newWorld(t)
			world.addOutsider(kind, outsider, config.PolicyDocument{Places: []string{"question"}})
			if _, problem := world.ask(world.saying(`{"role": "user", "content": "Call 98765 43210"}`)); problem != nil {
				t.Fatal(problem)
			}
			if len(outsider.got) != 1 || !strings.Contains(outsider.got[0], "Call [PHONE_1]") {
				t.Errorf("it was asked %q", outsider.got)
			}
			if settled := world.limiter.settled; len(settled) != 1 || settled[0].MicroRupees != 7 {
				t.Errorf("paid %+v for the check", settled) // the question itself is paid when its answer has left
			}
			world.asked()

			answer, problem := world.ask(world.saying(`{"role": "user", "content": "attack them"}`))
			if problem == nil || problem.Code != chat.CodeGuardrailRefused || world.asked() != "" {
				t.Errorf("got %v", problem)
			}
			if found := answer.Trace().Guardrails; len(found) != 1 || found[0].Kind != kind || found[0].Action != "refused" {
				t.Errorf("the trace says %+v", found)
			}
		})
	}
}

// Nobody can ask somebody outside after each sentence. So the answer is made whole first, and streamed afterwards.
func TestSomebodyElseChecksAStreamedAnswer(t *testing.T) {
	world := newWorld(t)
	world.addOutsider("harmful", moderator(), config.PolicyDocument{Places: []string{"answer"}})
	question := world.question("team", "a")
	question.Request.Stream = true
	answer, problem := world.ask(question)
	if problem != nil {
		t.Fatal(problem)
	}
	if text, _ := readAll(t, answer.Stream); text != "Fine." {
		t.Errorf("got %q", text)
	}
	world.says("a", saysText("Plan the attack."))
	question = world.question("team", "a")
	question.Request.Stream = true
	if _, problem := world.ask(question); problem == nil || problem.Status != 422 {
		t.Errorf("got %v", problem)
	}
}

func TestOnlyChosenKindsOfHarm(t *testing.T) {
	world := newWorld(t)
	check := world.addOutsider("harmful", moderator(), config.PolicyDocument{Places: []string{"question"}})
	check.List = []string{"self-harm"}
	if _, problem := world.ask(world.saying(`{"role": "user", "content": "attack them"}`)); problem != nil {
		t.Error(problem)
	}
}

func TestACheckThatDoesNotWork(t *testing.T) {
	cases := map[string]func(*world, *outsider, *config.CheckDocument){
		"too slow":      func(_ *world, outsider *outsider, _ *config.CheckDocument) { outsider.isSlow = true },
		"nonsense":      func(_ *world, outsider *outsider, _ *config.CheckDocument) { outsider.saysFine = `{"ok": 1}` },
		"not there":     func(_ *world, _ *outsider, check *config.CheckDocument) { check.ModelID = "gone" },
		"no moderation": func(_ *world, _ *outsider, check *config.CheckDocument) { check.ModelID = "model a" },
		"not for secret": func(world *world, _ *outsider, _ *config.CheckDocument) {
			world.document.Providers[4].DataLevel = "public"
		},
	}
	for name, breakIt := range cases {
		for _, passes := range []bool{false, true} {
			t.Run(name, func(t *testing.T) {
				synctest.Test(t, func(t *testing.T) {
					world, outsider := newWorld(t), service()
					check := world.addOutsider("web", outsider, config.PolicyDocument{Places: []string{"question"}})
					if passes {
						check.IfItFails = "pass"
					}
					breakIt(world, outsider, check)
					begin := time.Now()
					answer, problem := world.ask(world.question("team", "a"))
					if (problem == nil) != passes || time.Since(begin) > longestCheck {
						t.Errorf("passes %v: got %v after %s", passes, problem, time.Since(begin))
					}
					if found := answer.Trace().Guardrails; len(found) != 1 || (found[0].Action == "failed") != passes {
						t.Errorf("the trace says %+v", found)
					}
				})
			})
		}
	}
}

// No result is no permission.
func TestAModerationWithoutAResult(t *testing.T) {
	for name, says := range map[string]string{"empty": `{"results": []}`, "nothing": `{}`, "no JSON": `<html>`, "another form": `{"results": "fine"}`} {
		world, outsider := newWorld(t), moderator()
		outsider.saysFine = says
		world.addOutsider("harmful", outsider, config.PolicyDocument{Places: []string{"question"}})
		if _, problem := world.ask(world.question("team", "a")); problem == nil || world.asked() != "" {
			t.Errorf("%s: a question went on that nobody has judged", name)
		}
	}
}

func TestSomebodyElseIsOnlyAskedWhenThePolicyIsMeant(t *testing.T) {
	outsider, world := service(), newWorld(t)
	only := []config.ConditionDocument{{About: "label", Label: "region", Values: []string{"south"}}}
	world.addOutsider("web", outsider, config.PolicyDocument{Places: []string{"question"}, OnlyFor: only})
	for region, expected := range map[string]int{"north": 0, "south": 1} {
		outsider.got = nil
		question := world.question("team", "a")
		question.Labels = map[string]string{"region": region}
		if _, problem := world.ask(question); problem != nil || len(outsider.got) != expected {
			t.Errorf("%s: %v, and somebody was asked %q", region, problem, outsider.got)
		}
	}
}

// Otherwise the dashboard would call the time of somebody else our own.
func TestTheWaitForSomebodyElseIsNotOurs(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world, outsider := newWorld(t), service()
		check := world.addOutsider("web", outsider, config.PolicyDocument{Places: []string{"question", "answer"}})
		check.IfItFails, outsider.isSlow = "pass", true
		answer, problem := world.ask(world.question("team", "a"))
		if problem != nil || answer.WaitedForProviders() != 10*time.Second { // twice five
			t.Errorf("got %v after a wait of %s", problem, answer.WaitedForProviders())
		}
	})
}

// Only somebody outside needs the whole answer. For our own checks the words go on as they come.
func TestWhoNeedsTheWholeAnswer(t *testing.T) {
	for name, test := range map[string]struct {
		place     string
		isOutside bool
		expected  bool
	}{
		"our own words, in the answer": {"answer", false, false}, "somebody else, in the answer": {"answer", true, true},
		"somebody else, before a tool": {"before_tool", true, true}, "somebody else, in the question": {"question", true, false},
	} {
		world := newWorld(t)
		if test.isOutside {
			world.addOutsider("web", service(), config.PolicyDocument{Places: []string{test.place}})
		} else {
			world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}}, config.PolicyDocument{Places: []string{test.place}})
		}
		question := world.question("team", "a")
		choices, problem := world.pipeline.choose(t.Context(), question, &story{})
		if problem != nil {
			t.Fatal(problem)
		}
		if needs := newGuard(question, "", choices).asksOutside(); needs != test.expected {
			t.Errorf("%s: got %v", name, needs)
		}
	}
}
