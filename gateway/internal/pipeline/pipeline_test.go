package pipeline

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

func fails(kind providers.FailureKind) behaviour { return behaviour{fails: kind} }

func TestAWholeAnswer(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil {
			t.Fatal(problem)
		}
		if text := *answer.Whole.Choices[0].Message.Content; text != "It is on its way." || answer.Whole.Usage.TotalTokens != 7 {
			t.Errorf("got %q with %+v", text, answer.Whole.Usage)
		}
		if answer.Whole.Model != "a" || answer.Model.Name != "a" || answer.Fallbacks != 0 || answer.Stream != nil {
			t.Errorf("got %+v", answer)
		}
		if answer.WaitedForProviders() != time.Second {
			t.Errorf("we say that we waited %s for the provider", answer.WaitedForProviders())
		}
		if world.providers.closed != 1 {
			t.Error("the stream was not closed")
		}
	})
}

func TestAStreamedAnswer(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		question := world.question("team", "auto")
		question.Request.Stream = true
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		if answer.Whole != nil {
			t.Error("there is a whole answer too")
		}
		pieces := 0
		for {
			chunk, err := answer.Stream.Next()
			if err == io.EOF {
				break
			}
			if err != nil || chunk.Model != "a" {
				t.Fatalf("got the model %q and %v", chunk.Model, err)
			}
			pieces++
		}
		answer.Stream.Close()
		if pieces != 6 || world.providers.closed != 1 {
			t.Errorf("%d pieces; closed %d times", pieces, world.providers.closed)
		}
	})
}

// Every kind of failure, once as whole and once as streamed answer: who is asked, and what the caller gets.
func TestWhatHappensAfterAFailure(t *testing.T) {
	cases := []struct {
		name     string
		script   []behaviour // of the first model
		expected string
		status   int // 0: an answer
	}{
		{"works at the second attempt", []behaviour{fails(providers.ServerError), answers}, "a:server_error a:answered", 0},
		{"fails twice", []behaviour{fails(providers.ServerError)}, "a:server_error a:server_error b:answered", 0},
		{"unreachable", []behaviour{fails(providers.Unreachable)}, "a:unreachable a:unreachable b:answered", 0},
		{"too slow", []behaviour{fails(providers.TooSlow)}, "a:too_slow b:answered", 0},
		{"too busy", []behaviour{fails(providers.RateLimited)}, "a:rate_limited b:answered", 0},
		{"our wrong key", []behaviour{fails(providers.OurMistake)}, "a:our_mistake b:answered", 0},
		{"the caller's mistake", []behaviour{fails(providers.CallersMistake)}, "a:callers_mistake", http.StatusBadRequest},
		{"the caller left", []behaviour{fails(providers.CallerLeft)}, "a:caller_left", StatusCallerLeft},
	}
	for _, testCase := range cases {
		for _, stream := range []bool{false, true} {
			synctest.Test(t, func(t *testing.T) {
				world := newWorld(t)
				world.says("a", testCase.script...)
				question := world.question("team", "auto")
				question.Request.Stream = stream
				answer, problem := world.ask(question)

				if got := results(answer); got != testCase.expected {
					t.Errorf("%s: %q, expected %q", testCase.name, got, testCase.expected)
				}
				if (testCase.status == 0) != (problem == nil) || problem != nil && problem.Status != testCase.status {
					t.Errorf("%s: got %v", testCase.name, problem)
				}
				if problem == nil && answer.Model.Name == "b" && answer.Fallbacks != 1 {
					t.Errorf("%s: %d fallbacks", testCase.name, answer.Fallbacks)
				}
			})
		}
	}
}

// Someone who wants the whole answer has seen nothing yet, so a break in the middle can be repaired.
func TestABreakInTheMiddleOfAWholeAnswerIsHidden(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", behaviour{breaksOff: true})
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil || results(answer) != "a:broken_answer a:broken_answer b:answered" {
			t.Errorf("got %q and %v", results(answer), problem)
		}
		if text := *answer.Whole.Choices[0].Message.Content; text != "It is on its way." {
			t.Errorf("the pieces of two answers were mixed: %q", text)
		}
	})
}

func TestTheWaitBeforeASecondAttempt(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", behaviour{fails: providers.ServerError, firstWord: 2 * time.Second}, answers)
		begin := time.Now()
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil {
			t.Fatal(problem)
		}
		if answer.WaitedForProviders() != 3*time.Second {
			t.Errorf("we say that we waited %s for the provider", answer.WaitedForProviders())
		}
		if ours := time.Since(begin) - 3*time.Second; ours < 100*time.Millisecond || ours > 300*time.Millisecond {
			t.Errorf("we waited %s", ours)
		}
	})
}

func TestTheCallerLeavesDuringTheWait(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", fails(providers.ServerError))
		ctx, leave := context.WithCancel(t.Context())
		time.AfterFunc(50*time.Millisecond, leave)
		_, problem := world.pipeline.Ask(ctx, world.question("team", "auto"))
		if problem == nil || problem.Status != StatusCallerLeft || world.asked() != "a" {
			t.Errorf("got %v", problem)
		}
	})
}

func TestNoAttemptBeginsAfterThirtySeconds(t *testing.T) {
	for _, testCase := range []struct {
		slow  time.Duration
		asked string
	}{{latestStart - 1, "a b"}, {latestStart, "a"}} {
		synctest.Test(t, func(t *testing.T) {
			world := newWorld(t)
			world.says("a", behaviour{fails: providers.TimedOut, firstWord: testCase.slow})
			_, problem := world.ask(world.question("team", "auto"))
			if asked := world.asked(); asked != testCase.asked {
				t.Errorf("after %s: %q were asked", testCase.slow, asked)
			}
			if testCase.asked == "a" && (problem == nil || problem.Code != chat.CodeAllProvidersFailed || problem.RetryAfter != time.Second) {
				t.Errorf("got %+v", problem)
			}
		})
	}
}

func TestEveryProviderFails(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", behaviour{fails: providers.RateLimited, rest: 40 * time.Second})
		world.says("b", behaviour{fails: providers.RateLimited, rest: 20 * time.Second})
		world.says("c", behaviour{fails: providers.RateLimited, rest: 30 * time.Second})

		answer, problem := world.ask(world.question("team", "auto"))
		if problem == nil || problem.Status != http.StatusServiceUnavailable || problem.Code != chat.CodeAllProvidersFailed {
			t.Fatalf("got %v", problem)
		}
		if problem.RetryAfter != 20*time.Second {
			t.Errorf("we say: again in %s", problem.RetryAfter)
		}
		if answer.Model != nil || len(answer.Attempts) != 3 {
			t.Errorf("got %+v", answer)
		}

		// While all rest, nobody is asked. After 20 seconds the second may be asked again.
		world.asked()
		if answer, problem = world.ask(world.question("team", "auto")); problem == nil || results(answer) != "a:skipped b:skipped c:skipped" {
			t.Errorf("got %q and %v", results(answer), problem)
		}
		world.says("b", answers)
		time.Sleep(20 * time.Second)
		if answer, problem = world.ask(world.question("team", "auto")); problem != nil || results(answer) != "a:skipped b:answered" || answer.Fallbacks != 1 {
			t.Errorf("got %q and %v", results(answer), problem)
		}
	})
}

func TestWhenNobodyRestsWeStillAskForASecond(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		for _, name := range []string{"a", "b", "c"} {
			world.says(name, fails(providers.OurMistake))
		}
		if _, problem := world.ask(world.question("team", "auto")); problem == nil || problem.RetryAfter != time.Second {
			t.Errorf("got %+v", problem)
		}
	})
}

func TestAModelThatKeepsFailingIsNoLongerAsked(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", fails(providers.TooSlow))
		for range 5 {
			if _, problem := world.ask(world.question("team", "auto")); problem != nil {
				t.Fatal(problem)
			}
		}
		if answer, _ := world.ask(world.question("team", "auto")); results(answer) != "a:skipped b:answered" {
			t.Errorf("after five failures: %q", results(answer))
		}
	})
}

// A stream counts when it has ended, not when it began.
func TestWhatTheBreakerLearnsFromAStream(t *testing.T) {
	cases := []struct {
		name        string
		script      behaviour
		pieces      int // how many the caller reads before leaving. -1: all
		stillPasses bool
	}{
		{"to the end", behaviour{}, -1, true},
		{"breaks off", behaviour{breaksOff: true}, -1, false},
		{"the caller leaves", behaviour{breaksOff: true}, 1, true},
	}
	for _, testCase := range cases {
		synctest.Test(t, func(t *testing.T) {
			world := newWorld(t)
			world.says("a", testCase.script)
			for range 5 {
				question := world.question("team", "auto")
				question.Request.Stream = true
				answer, problem := world.ask(question)
				if problem != nil {
					t.Fatal(problem)
				}
				for piece := 0; piece != testCase.pieces; piece++ {
					if _, err := answer.Stream.Next(); err != nil {
						break
					}
				}
				answer.Stream.Close()
			}
			answer, _ := world.ask(world.question("team", "auto"))
			if passes := !strings.HasPrefix(results(answer), "a:skipped"); passes != testCase.stillPasses {
				t.Errorf("%s, five times: then %q", testCase.name, results(answer))
			}
		})
	}
}

func TestAModelHasALimitedNumberOfPlaces(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.usePlaces(1)
		question := world.question("team", "auto")
		question.Request.Stream = true
		first, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		if second, _ := world.ask(world.question("team", "auto")); results(second) != "a:skipped b:answered" {
			t.Errorf("while the first is running: %q", results(second))
		}
		first.Stream.Close()
		if third, _ := world.ask(world.question("team", "auto")); results(third) != "a:answered" {
			t.Errorf("after it: %q", results(third))
		}
	})
}

func TestTheFastestIsLearned(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Routes[0].Strategy = "fastest"
		world.says("a", behaviour{firstWord: 3 * time.Second})
		world.says("b", behaviour{firstWord: time.Second})
		world.says("c", behaviour{firstWord: 2 * time.Second})
		for number := range 200 {
			question := world.question("team", "auto")
			question.Session = fmt.Sprintf("request-%d", number)
			if _, problem := world.ask(question); problem != nil {
				t.Fatal(problem)
			}
		}
		asked := strings.Fields(world.asked())
		// A few tried the others. Once all are measured, every request goes to the fastest.
		if last := asked[len(asked)-1]; last != "b" {
			t.Errorf("the last one went to %s", last)
		}
		if quickest := strings.Count(strings.Join(asked, ""), "b"); quickest < 100 {
			t.Errorf("only %d of 200 went to the fastest model", quickest)
		}
	})
}

func TestChaos(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		withChaos := world.question("team", "auto")
		withChaos.FailingProvider = "p-a"
		for range 5 {
			answer, problem := world.ask(withChaos)
			if problem != nil || results(answer) != "a:chaos b:answered" {
				t.Fatalf("got %q and %v", results(answer), problem)
			}
		}
		if answer, _ := world.ask(withChaos); results(answer) != "a:skipped b:answered" {
			t.Errorf("the breaker did not open: %q", results(answer))
		}
		if strings.Contains(world.asked(), "a") {
			t.Error("the failing provider was really asked")
		}

		// Nobody else notices: not the same key without the header, and not another key with it.
		if answer, _ := world.ask(world.question("team", "auto")); results(answer) != "a:answered" {
			t.Errorf("without the header: %q", results(answer))
		}
		other := world.question("team", "auto")
		stranger := *other.Caller.Key
		stranger.CountsAs = "another key"
		other.Caller.Key, other.FailingProvider = &stranger, "p-a"
		if answer, _ := world.ask(other); results(answer) != "a:chaos b:answered" {
			t.Errorf("another key: %q", results(answer))
		}
	})
}

func TestReadChaos(t *testing.T) {
	for header, expected := range map[string]string{"": "", "fail-provider=groq": "groq", " fail-provider=groq ": "groq"} {
		if provider, problem := ReadChaos(header); provider != expected || problem != nil {
			t.Errorf("%q: got %q and %v", header, provider, problem)
		}
	}
	for _, header := range []string{"groq", "fail-provider=", "fail-provider", "fail=groq", " "} {
		if provider, problem := ReadChaos(header); provider != "" || problem == nil || problem.Status != http.StatusBadRequest {
			t.Errorf("%q: got %q and %v", header, provider, problem)
		}
	}
}

func TestWhatTheCallerIsTold(t *testing.T) {
	cases := map[string]*providers.Failure{
		"The provider groq refused the request: Too many images.": {Kind: providers.CallersMistake, Provider: "groq", Explanation: "Too many images."},
		"The provider groq refused the request.":                  {Kind: providers.CallersMistake, Provider: "groq"},
	}
	for expected, failure := range cases {
		if problem := explain(failure); problem.Message != expected || problem.Status != http.StatusBadRequest {
			t.Errorf("got %+v", problem)
		}
	}
}

func TestAnErrorOfAnotherKindIsABrokenAnswer(t *testing.T) {
	strange := errors.New("strange")
	if failure := asFailure(strange); failure.Kind != providers.BrokenAnswer || failure.Cause != strange {
		t.Errorf("got %+v", failure)
	}
}

// If only good answers counted, a model that never answers in time would look fast.
func TestAModelThatWasTooSlowIsNoLongerTheFastest(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.says("a", behaviour{firstWord: 20 * time.Second, fails: providers.TooSlow})
		if _, problem := world.ask(world.question("team", "auto")); problem != nil {
			t.Fatal(problem)
		}
		if waited, isKnown := world.pipeline.speeds.FirstWord("a", time.Now()); !isKnown || waited < 20*time.Second {
			t.Errorf("we believe that it needs %s", waited)
		}
		if _, isKnown := world.pipeline.speeds.FirstWord("c", time.Now()); isKnown {
			t.Error("nobody has asked this one")
		}

		world = newWorld(t)
		world.says("a", behaviour{firstWord: time.Second, fails: providers.ServerError})
		if _, problem := world.ask(world.question("team", "auto")); problem != nil {
			t.Fatal(problem)
		}
		if _, isKnown := world.pipeline.speeds.FirstWord("a", time.Now()); isKnown {
			t.Error("an error says nothing about how fast a model is")
		}
	})
}
