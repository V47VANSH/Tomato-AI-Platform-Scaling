package pipeline

import (
	"context"
	"fmt"
	"slices"
	"strings"
	"testing"
	"testing/synctest"

	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// pretendCache remembers the last answer that it was given, and hands it to everybody.
type pretendCache struct {
	kept    *cache.Answer
	searchs int
	models  []string
}

func (pretend *pretendCache) Find(_ context.Context, _ *cache.Question, _ cache.Policy, models []string) (cache.Answer, cache.Result) {
	pretend.searchs++
	pretend.models = models
	if pretend.kept == nil {
		return cache.Answer{}, cache.Missed
	}
	return *pretend.kept, cache.SameWords
}

func (pretend *pretendCache) Keep(_ cache.Question, answer cache.Answer) { pretend.kept = &answer }

const usual = "What is your refund policy?"

func TestAnAnswerIsKeptAndCostsNothingTheSecondTime(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for _, isStream := range []bool{false, true} {
			world := newWorld(t)
			world.switchCacheOn()
			for round, want := range []struct {
				result cache.Result
				asked  string
			}{{cache.Missed, "a"}, {cache.SameWords, ""}} {
				question := world.question("team", "default").says(usual)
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
				answer.Finish(t.Context())
				if text != "It is on its way." || answer.CacheResult != want.result || answer.Model.Name != "a" || world.asked() != want.asked {
					t.Errorf("stream %v, round %d: %q %s of %s", isStream, round, text, answer.CacheResult, answer.Model.Name)
				}
				trace := answer.Trace()
				if trace.CacheResult != string(want.result) || !strings.Contains(string(trace.Response), "on its way") || (trace.InputTokens == 0) != (round == 1) {
					t.Errorf("round %d has the trace %+v", round, trace)
				}
			}
			if used := world.limiter.settled[1]; used.MicroRupees != 0 || used.Tokens != 0 || used.Requests != 1 {
				t.Errorf("an answer from the cache was counted as %+v", used)
			}
			if world.limiter.records[1] != "" {
				t.Errorf("it is in the ledger: %s", world.limiter.records[1])
			}
		}
	})
}

func TestWhoIsNeverAnsweredFromTheCache(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for name, change := range map[string]func(world *world, question *Question){
			"a team without a cache": func(world *world, question *Question) { *question = world.question("test-team", "default").says(usual) },
			"no texts are kept":      func(_ *world, question *Question) { question.Caller.Key.KeepsTexts = false },
			"the caller says no":     func(_ *world, question *Question) { question.SkipsCache = true },
			"a request for chaos":    func(_ *world, question *Question) { question.FailingProvider = "p-c" },
			"an agent":               func(_ *world, question *Question) { question.Caller.Key.OwnerKind = config.OwnedByAgent },
			"an evaluation":          func(_ *world, question *Question) { question.Caller.IsEvaluation = true },
			"a personal route":       func(_ *world, question *Question) { question.Caller.Key.Team.DefaultRoute.IsPersonal = true },
			"personal data":          func(_ *world, question *Question) { *question = question.says("Who has the number +91 98765 43210?") },
			"a secret": func(_ *world, question *Question) {
				*question = question.says("What is sk-proj-abcdefghijklmnopqrstuvwxyz0123456789ABCD for?")
			},
			"about the caller": func(_ *world, question *Question) { *question = question.says("Where is my order?") },
			"a tool": func(_ *world, question *Question) {
				question.Request.Tools = append(question.Request.Tools, []byte("{}"))
			},
			"a high temperature": func(_ *world, question *Question) { question.Request.Temperature = new(0.31) },
		} {
			world := newWorld(t)
			world.switchCacheOn()
			world.cache.kept = &cache.Answer{Text: "kept", Model: "a"}
			question := world.question("team", "default").says(usual)
			change(world, &question)
			answer, _ := world.ask(question)
			answer.Finish(t.Context())
			if world.cache.searchs != 0 || world.cache.kept.Text != "kept" || answer.Trace().CacheResult != "bypass" {
				t.Errorf("%s: the cache was asked %d times and has %q", name, world.cache.searchs, world.cache.kept.Text)
			}
		}
	})
}

func TestOnlyAnswersOfModelsThatWouldBeAsked(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.switchCacheOn()
		world.cache.kept = &cache.Answer{Text: "kept", Model: "a"}
		world.document.Providers[0].DataLevel = "public" // that of model a
		answer, problem := world.ask(world.question("team", "default").says(usual))
		if problem != nil || answer.CacheResult != cache.Missed || answer.Model.Name != "b" || strings.Join(world.cache.models, " ") != "b c" {
			t.Errorf("got an answer of %+v, looked for %v", answer.Model, world.cache.models)
		}
	})
}

func TestWhatIsNotKept(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for name, says := range map[string]behaviour{
			"it broke off":             {breaksOff: true},
			"it calls a tool":          {calls: `{"id": 5}`},
			"the model said a number":  {says: "Call +91 98765 43210 for that."},
			"it is longer than a page": {says: strings.Repeat("word ", 10_000)},
		} {
			world := newWorld(t)
			world.switchCacheOn()
			world.document.Routes[0].Targets = world.document.Routes[0].Targets[:1]
			world.says("a", says)
			question := world.question("team", "default").says(usual)
			question.Request.Stream = true
			answer, problem := world.ask(question)
			if problem != nil {
				t.Fatal(problem)
			}
			for _, err := answer.Stream.Next(); err == nil; _, err = answer.Stream.Next() {
			}
			answer.Stream.Close()
			answer.Finish(t.Context())
			if world.cache.searchs != 1 || world.cache.kept != nil {
				t.Errorf("%s: searched %d times and kept %+v", name, world.cache.searchs, world.cache.kept)
			}
		}
	})
}

// A policy that somebody has made after the answer was kept counts for it all the same.
func TestAKeptAnswerIsCheckedAgain(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.switchCacheOn()
		world.cache.kept = &cache.Answer{Text: "Better go to Zomato.", Model: "a"}
		world.document.GuardrailGroups = []config.GuardrailGroupDocument{{ID: "words", Name: "words", Checks: []config.CheckDocument{{Kind: "words", WhenFound: "refuse", IfItFails: "refuse", List: []string{"zomato"}}}}}
		world.document.Policies = []config.PolicyDocument{{ID: "policy", Name: "Others", GroupID: "words", IsForAll: true, Places: []string{"answer"}}}
		if _, problem := world.ask(world.question("team", "default").says(usual)); problem == nil || problem.Code != chat.GuardrailRefused("", false).Code {
			t.Errorf("got %v", problem)
		}
	})
}

func TestTheNumbersOfAKeptAnswer(t *testing.T) {
	world := newWorld(t)
	world.switchCacheOn()
	world.cache.kept = &cache.Answer{Text: "kept", Model: "a", InputTokens: 7, OutputTokens: 2}
	answer, problem := world.ask(world.question("team", "default").says(usual))
	if problem != nil {
		t.Fatal(problem)
	}
	if usage := answer.Whole.Usage; usage.PromptTokens != 7 || usage.CompletionTokens != 2 || usage.TotalTokens != 9 {
		t.Errorf("got %+v", usage)
	}
}

// Each route has its own answers. One can be for customers and have other settings.
func TestEachRouteHasItsOwnAnswers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.switchCacheOn()
		var places []string
		for _, name := range []string{"default", "backwards", "a"} {
			answer, problem := world.ask(world.question("team", name).says(usual))
			if problem != nil {
				t.Fatal(problem)
			}
			if answer.story.forCache == nil {
				t.Fatalf("%s: it cannot be kept", name)
			}
			place := fmt.Sprintf("%+v", *answer.story.forCache)
			if slices.Contains(places, place) {
				t.Errorf("%s shares its answers with another one", name)
			}
			places = append(places, place)
		}
	})
}

// The caller leaves after the last word, and before we know that it was the last one.
func TestACallerLeavesTooEarlyForTheCache(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.switchCacheOn()
		world.says("a", saysText("Fine."))
		question := world.question("team", "default").says(usual)
		question.Request.Stream = true
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		for {
			chunk, err := answer.Stream.Next()
			if err != nil {
				t.Fatal(err)
			}
			if len(chunk.Choices) > 0 && chunk.Choices[0].FinishReason != nil {
				break
			}
		}
		answer.Stream.Close()
		answer.Finish(t.Context())
		if world.cache.kept != nil {
			t.Errorf("kept %+v", world.cache.kept)
		}
	})
}

// "auto" is the default route of the team. After the team has chosen another one, the old answers do not count any more.
func TestAnotherDefaultRouteHasOtherAnswers(t *testing.T) {
	world := newWorld(t)
	world.switchCacheOn()
	var places []string
	for _, route := range []string{"default", "backwards"} {
		world.document.Teams[0].DefaultRouteID = route
		answer, problem := world.ask(world.question("team", "auto").says(usual))
		if problem != nil || answer.story.forCache == nil {
			t.Fatal(problem)
		}
		places = append(places, fmt.Sprintf("%+v", *answer.story.forCache))
	}
	if places[0] == places[1] {
		t.Error("both routes share their answers")
	}
}

// The last sentence is judged after the model has finished. What was refused then must not wait for the next one who asks.
func TestARefusedAnswerIsNotKept(t *testing.T) {
	for says, isKept := range map[string]bool{"It is basil.": false, "It is mint.": true} {
		world := newWorld(t)
		world.switchCacheOn()
		world.addPolicy(config.CheckDocument{Kind: "words", List: []string{"basil"}}, config.PolicyDocument{Places: []string{"answer"}})
		world.says("a", saysText(says))
		question := world.question("team", "default").says(usual)
		question.Request.Stream = true
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		_, problem = hearOut(t, answer.Stream)
		answer.Finish(t.Context())
		if (problem == nil) != isKept || (world.cache.kept != nil) != isKept {
			t.Errorf("%s: got %v, and the cache has %v", says, problem, world.cache.kept)
		}
	}
}
