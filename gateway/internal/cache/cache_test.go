package cache

import (
	"bytes"
	"context"
	"errors"
	"log/slog"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// pretendStore has one answer to one question, in one place.
type pretendStore struct {
	has     *Similar
	words   string
	isDown  bool
	written []Answer

	hasNothingSimilar bool
}

func (store *pretendStore) FindSame(_ context.Context, question Question, _ time.Duration, _ []string) (Answer, bool, bool, error) {
	if store.isDown {
		return Answer{}, false, false, errors.New("no connection")
	}
	if store.has == nil {
		return Answer{}, false, false, nil
	}
	return store.has.Answer, store.words == question.words, true, nil
}

func (store *pretendStore) FindSimilar(context.Context, Question, []float32, Policy, []string, int) ([]Similar, error) {
	if store.hasNothingSimilar {
		return nil, nil
	}
	return []Similar{*store.has}, nil
}

func (store *pretendStore) Keep(_ context.Context, _ Question, _ []float32, answer Answer) error {
	if store.isDown {
		return errors.New("no connection")
	}
	store.written = append(store.written, answer)
	return nil
}

func (store *pretendStore) ForgetOld(context.Context, int) error { return nil }

// pretendModels are as sure as the test wants.
type pretendModels struct {
	sure  float64
	takes time.Duration
	asked int

	compared int
}

func (models *pretendModels) Embed(ctx context.Context, _ string) ([]float32, error) {
	models.asked++
	select {
	case <-time.After(models.takes):
		return []float32{1}, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

func (models *pretendModels) Compare(context.Context, string, []string) ([]float64, error) {
	models.compared++
	return []float64{models.sure}, nil
}

func ask(t *testing.T, text string) Question {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(`{"model": "auto", "messages": [{"role": "user", "content": "` + text + `"}]}`))
	if problem != nil {
		t.Fatal(problem)
	}
	question, isPossible := ReadQuestion("team", request, Setting{})
	if !isPossible {
		t.Fatalf("%q is not for the cache", text)
	}
	return question
}

func TestWhenItIsAHit(t *testing.T) {
	kept := &Similar{Question: "What is your refund policy?", Answer: Answer{Text: "Within a day.", Model: "a"}}
	for name, testCase := range map[string]struct {
		question string
		store    pretendStore
		models   pretendModels
		want     Result
		embedded int
	}{
		"nothing is there":               {"What is your refund policy?", pretendStore{}, pretendModels{sure: 1}, Missed, 0},
		"the same with other politeness": {"Hi, can you tell me what the refund policy is?", pretendStore{has: kept, words: "what refund policy"}, pretendModels{}, SameWords, 0},
		"the judge is sure":              {"How do refunds work?", pretendStore{has: kept}, pretendModels{sure: 0.9}, OtherWords, 1},
		"the judge is not sure":          {"How do refunds work?", pretendStore{has: kept}, pretendModels{sure: 0.89}, Missed, 1},
		"the models are too slow":        {"How do refunds work?", pretendStore{has: kept}, pretendModels{sure: 1, takes: time.Second}, Missed, 1},
		"a text with lines":              {`Is this right?\nx = 1`, pretendStore{has: kept}, pretendModels{sure: 1}, Missed, 0},
	} {
		synctest.Test(t, func(t *testing.T) {
			cache := Open(&testCase.store, &testCase.models, UsualLongestSearch)
			defer cache.Close()
			begin := time.Now()
			answer, result := cache.Find(t.Context(), ask(t, testCase.question), Policy{}, nil)
			if result != testCase.want || (answer.Text != "") != (result != Missed) || testCase.models.asked != testCase.embedded {
				t.Errorf("%s: got %q and %s, after %d questions to the model", name, answer.Text, result, testCase.models.asked)
			}
			if took := time.Since(begin); took > UsualLongestSearch {
				t.Errorf("%s: it took %s", name, took)
			}
		})
	}
}

func TestAfterAFailureItRests(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		kept := &Similar{Answer: Answer{Text: "Yes.", Model: "a"}}
		store := &pretendStore{has: kept, words: "open", isDown: true}
		cache := Open(store, &pretendModels{}, UsualLongestSearch)
		defer cache.Close()
		question := ask(t, "open?")
		_, whileDown := cache.Find(t.Context(), question, Policy{}, nil)
		store.isDown = false
		_, whileResting := cache.Find(t.Context(), question, Policy{}, nil)
		time.Sleep(restAfterFailure)
		_, later := cache.Find(t.Context(), question, Policy{}, nil)
		if whileDown != Missed || whileResting != Missed || later != SameWords {
			t.Errorf("got %s, %s and %s", whileDown, whileResting, later)
		}
	})
}

func TestAnswersAreWrittenBesideTheRequests(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store := &pretendStore{}
		cache := Open(store, &pretendModels{takes: time.Second}, UsualLongestSearch)
		defer cache.Close()
		begin := time.Now()
		cache.Keep(ask(t, "Open?"), Answer{Text: "Yes."})
		if time.Since(begin) != 0 {
			t.Error("the caller had to wait")
		}
		time.Sleep(2 * time.Second)
		synctest.Wait() // the time has passed, but only this makes sure that the other goroutine has finished writing
		if len(store.written) != 1 || store.written[0].Text != "Yes." {
			t.Errorf("written: %+v", store.written)
		}
	})
}

func TestTheJudgeIsOnlyAskedAboutSomething(t *testing.T) {
	models := &pretendModels{sure: 1}
	cache := Open(&pretendStore{has: &Similar{}, hasNothingSimilar: true}, models, UsualLongestSearch)
	defer cache.Close()
	if _, result := cache.Find(t.Context(), ask(t, "How do refunds work?"), Policy{}, nil); result != Missed || models.asked != 1 || models.compared != 0 {
		t.Errorf("got %s after %d comparisons", result, models.compared)
	}
}

func TestAnAnswerThatCannotBeKeptIsInTheLog(t *testing.T) {
	var log bytes.Buffer
	before := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&log, nil)))
	defer slog.SetDefault(before)
	synctest.Test(t, func(t *testing.T) {
		for _, store := range []*pretendStore{{}, {isDown: true}} {
			log.Reset()
			cache := Open(store, &pretendModels{}, UsualLongestSearch)
			cache.Keep(ask(t, "Open?"), Answer{Text: "Yes."})
			time.Sleep(time.Second)
			cache.Close()
			if strings.Contains(log.String(), "the cache could not write") != store.isDown {
				t.Errorf("the log says %q", log.String())
			}
		}
	})
}
