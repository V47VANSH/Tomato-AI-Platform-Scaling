package pipeline

import (
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

// withShadow gives the team a route "tried" with model a, that sends copies to model b.
func withShadow(t *testing.T, percent int) *world {
	t.Helper()
	world := newWorld(t)
	owner := "team"
	tried := route("tried", &owner, "a")
	tried.Shadow = &config.ShadowDocument{Model: "b", Percent: percent}
	world.document.Routes = append(world.document.Routes, tried)
	world.give("team", "a b", "default tried")
	return world
}

// askWithCopy asks, and then does what the API does after the last word. isCopied is false if there was no copy, or if it was
// kept back.
func (world *world) askWithCopy(question Question) (live Answer, copied records.Trace, isCopied bool) {
	world.t.Helper()
	live, problem := world.ask(question)
	if problem != nil {
		world.t.Fatal(problem)
	}
	if live.Stream != nil {
		if err := listen(live.Stream); err != nil {
			world.t.Log("the live answer broke off:", err)
		}
	}
	live.Finish(world.t.Context())
	shadow := live.ShadowFor(question)
	if shadow == nil {
		return live, records.Trace{}, false
	}
	copied, isCopied = world.pipeline.AskShadow(world.t.Context(), question, shadow)
	return live, copied, isCopied
}

func TestACopyGoesToTheShadow(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for _, isStream := range []bool{false, true} {
			world := withShadow(t, 100)
			world.says("b", behaviour{firstWord: 3 * time.Second, says: "Call 98765 43210 now."})
			question := world.question("team", "tried").says("My number is 98765 11111")
			question.Request.Stream = isStream
			live, trace, isCopied := world.askWithCopy(question)
			if !isCopied || live.Model.Name != "a" || world.asked() != "a b" {
				t.Fatalf("stream %v: there is a copy: %v, and %q answered", isStream, isCopied, live.Model.Name)
			}
			if trace.Kind != "shadow" || *trace.ParentRequestID != "request" || trace.RequestID == "request" || trace.Route != "tried" ||
				trace.RequestedModel != "b" || *trace.ServedModel != "b" || trace.StatusCode != 200 || trace.ErrorCode != nil || trace.TotalMs < 3000 {
				t.Errorf("stream %v: the trace is %+v", isStream, trace)
			}
			if trace.OverheadMs != 0 { // these three seconds are the model's, and not ours
				t.Errorf("stream %v: %v ms were ours", isStream, trace.OverheadMs)
			}
			if (trace.FirstTokenMs != nil) != isStream {
				t.Errorf("stream %v: the first word came after %v", isStream, trace.FirstTokenMs)
			}
			if texts := string(trace.Request) + string(trace.Response); strings.Contains(texts, "98765") || !strings.Contains(texts, "Call") {
				t.Errorf("the trace says %s", texts)
			}
			if sent := string(world.providers.got[1].Messages[0].Content); strings.Contains(sent, "98765") {
				t.Errorf("the shadow got %s", sent)
			}
		}
	})
}

// A copy costs money. It counts for the budgets, leaves room for live requests, and is not one more request of the key.
func TestWhoPaysForACopy(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t, 100)
		perMinute := 5
		world.document.Keys[0].RPMLimit = &perMinute
		world.askWithCopy(world.question("team", "tried"))
		live, copied := world.limiter.asked[0], world.limiter.asked[1]
		if live.Key.PerMinute == nil || live.CanWait || copied.Key.PerMinute != nil || !copied.CanWait {
			t.Errorf("asked for %+v and %+v", live, copied)
		}
		if used := world.limiter.settled; used[0].Requests != 1 || used[1].Requests != 0 || used[1].Tokens != 7 {
			t.Errorf("settled %+v", used)
		}
		if record := world.limiter.records[1]; !strings.Contains(record, `"is_check":true`) || !strings.Contains(record, `"model_id":"model b"`) {
			t.Errorf("the record is %s", record)
		}
	})
}

func TestWhenThereIsNoCopy(t *testing.T) {
	for _, test := range []struct {
		name   string
		change func(*world, *Question)
	}{
		{"nobody wants one", func(world *world, _ *Question) {
			world.document.Routes[len(world.document.Routes)-1].Shadow.Percent = 0
		}},
		{"the team has lost the model", func(world *world, _ *Question) {
			world.document.Routes[len(world.document.Routes)-1].Shadow.EndsAt = new(time.Now().Add(-time.Second))
		}},
		{"the route belongs to somebody else, who would not pay", func(world *world, _ *Question) {
			world.document.Routes[len(world.document.Routes)-1].TeamID = nil
		}},
		{"the caller has named a model", func(_ *world, question *Question) { question.Request.Model = "a" }},
		{"an evaluation asks", func(_ *world, question *Question) { question.Caller.IsEvaluation = true }},
		{"a test wants a failure", func(_ *world, question *Question) { question.FailingProvider = "p-c" }},
		{"the live answer broke off", func(world *world, question *Question) {
			world.says("a", behaviour{breaksOff: true})
			question.Request.Stream = true
		}},
	} {
		t.Run(test.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				world := withShadow(t, 100)
				test.change(world, &Question{})
				question := world.question("team", "tried")
				test.change(world, &question)
				if _, _, isCopied := world.askWithCopy(question); isCopied || strings.Contains(world.asked(), "b") {
					t.Error("there was a copy")
				}
			})
		})
	}
}

// What keeps a copy back says nothing about the model, so the report must not hear of it.
func TestACopyThatIsKeptBack(t *testing.T) {
	for _, test := range []struct {
		name   string
		change func(*world, *Question)
	}{
		{"it is too sensitive for this model", func(world *world, question *Question) {
			world.document.Providers[0].DataLevel, question.DataLevel = "confidential", config.Confidential
		}},
		{"it is too long", func(world *world, question *Question) {
			world.document.Models[1].ContextWindow = 10
		}},
	} {
		t.Run(test.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				world := withShadow(t, 100)
				test.change(world, &Question{})
				question := world.question("team", "tried")
				test.change(world, &question)
				if _, _, isCopied := world.askWithCopy(question); isCopied || strings.Contains(world.asked(), "b") {
					t.Error("there was a copy")
				}
			})
		})
	}
	synctest.Test(t, func(t *testing.T) { // the money for copies is used up
		world := withShadow(t, 100)
		question := world.question("team", "tried")
		live, _ := world.ask(question)
		live.Finish(t.Context())
		world.limiter.refusal = &limits.Refusal{Reason: limits.NoMoneyLeft}
		if _, isCopied := world.pipeline.AskShadow(t.Context(), question, live.ShadowFor(question)); isCopied {
			t.Error("a copy was made without money")
		}
	})
}

func TestAShadowThatFails(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t, 100)
		world.says("b", behaviour{fails: providers.ServerError})
		_, trace, isCopied := world.askWithCopy(world.question("team", "tried"))
		if !isCopied || trace.StatusCode != 503 || trace.ErrorCode == nil || trace.ServedModel != nil || trace.RequestedModel != "b" {
			t.Errorf("the trace is %+v", trace)
		}
		world.says("b", behaviour{breaksOff: true})
		question := world.question("team", "tried")
		question.Request.Stream = true
		if _, trace, _ = world.askWithCopy(question); trace.ErrorCode == nil || *trace.ErrorCode != "stream_broken" {
			t.Errorf("the trace of a broken answer is %+v", trace)
		}
	})
}

// Neither the cache nor the conversation may learn what a shadow says.
func TestNobodyHearsTheShadow(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t, 100)
		world.switchCacheOn()
		world.says("b", behaviour{says: "Something else."})
		question := world.question("team", "tried").says(usual)
		if _, _, isCopied := world.askWithCopy(question); !isCopied {
			t.Fatal("there was no copy")
		}
		if world.cache.kept.Model != "a" || world.cache.searchs != 1 {
			t.Errorf("the cache has %+v after %d searches", world.cache.kept, world.cache.searchs)
		}
		if _, _, isCopied := world.askWithCopy(question); isCopied { // this answer came from the cache
			t.Error("an answer from the cache was copied")
		}
	})
}

func TestAPartOfTheRequests(t *testing.T) {
	for _, test := range []struct{ percent, atLeast, atMost int }{
		{0, 0, 0},
		{30, 2700, 3300}, // more than six times the normal spread
		{100, 10_000, 10_000},
	} {
		synctest.Test(t, func(t *testing.T) {
			world := withShadow(t, test.percent)
			question := world.question("team", "tried")
			live, _ := world.ask(question)
			live.Finish(t.Context())
			copies := 0
			for range 10_000 {
				if live.ShadowFor(question) != nil {
					copies++
				}
			}
			if copies < test.atLeast || copies > test.atMost {
				t.Errorf("%d of 10,000 were copied, and it should be %d%%", copies, test.percent)
			}
		})
	}
}

func TestACopyThatJustFits(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for _, missing := range []int{0, 1} {
			world := withShadow(t, 100)
			needs := estimateNeeds(world.question("team", "tried").Request)
			world.document.Models[1].ContextWindow = needs.InputTokens + needs.OutputTokens - missing
			if _, _, isCopied := world.askWithCopy(world.question("team", "tried")); isCopied != (missing == 0) {
				t.Errorf("with %d tokens too few there is a copy: %v", missing, isCopied)
			}
		}
	})
}

// They have passed the question a moment ago, and nobody gets the answer.
func TestSomebodyElseDoesNotCheckACopy(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t, 100)
		moderator := moderator()
		world.addOutsider("harmful", moderator, config.PolicyDocument{Places: []string{"question", "answer"}})
		if _, _, isCopied := world.askWithCopy(world.question("team", "tried")); !isCopied || len(moderator.got) != 2 {
			t.Errorf("copied: %v, and %d checks for one question and one answer", isCopied, len(moderator.got))
		}
	})
}
