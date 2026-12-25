package cache

import (
	"context"
	"errors"
	"log/slog"
	"sync"
	"sync/atomic"
	"time"
)

const (
	// UsualLongestSearch is how long a caller waits for the cache at most. Nearly always it is a few milliseconds: only if there
	// are answers to a question that is much alike, our models have to look at it.
	UsualLongestSearch = 100 * time.Millisecond

	// restAfterFailure is how long nobody asks after the database or a model did not answer, so that not every request
	// waits for nothing.
	restAfterFailure = time.Second

	// surelySame is what the judge must say at least. Of 95 pairs that look alike and ask something else, it gave none more
	// than 0.13 (platform/services/embedder/tests/same_question).
	surelySame = 0.9

	mostCompared = 2 // of the most similar questions. Each takes the judge 20 ms

	mostWaiting  = 1000 // answers that wait to be written down. Then the next ones are not kept
	longestWrite = 5 * time.Second
	tidyEvery    = time.Minute

	// mostInOnePlace: a search compares a question with all in the same place, so it must not have too many.
	mostInOnePlace = 5000
)

// Policy is what a team has chosen.
type Policy struct {
	Similarity float64       // how alike two questions must be before the judge looks at them
	Lasts      time.Duration // how long an answer is good
}

// Answer is what a model has said to a question.
type Answer struct {
	Text  string
	Model string // the name of the model

	InputTokens, OutputTokens int
}

// Result says how a search ended, in the words of a trace.
type Result string

// The results.
const (
	SameWords  Result = "exact_hit"    // somebody has asked this, or the same with other polite words
	OtherWords Result = "semantic_hit" // our models are sure that somebody has asked the same
	Missed     Result = "miss"
	NotAsked   Result = "bypass" // this request must not get an answer from here
)

// Models are our two small models. *Embedder is them.
type Models interface {
	Embed(ctx context.Context, text string) ([]float32, error)
	Compare(ctx context.Context, question string, others []string) ([]float64, error)
}

// Store keeps the answers. *Database does.
type Store interface {
	// FindSame prefers an answer to the same words. isThere is false if there is no answer in this place at all.
	FindSame(ctx context.Context, question Question, lasts time.Duration, models []string) (answer Answer, isSame, isThere bool, err error)
	// FindSimilar returns the most similar questions first.
	FindSimilar(ctx context.Context, question Question, meaning []float32, policy Policy, models []string, most int) ([]Similar, error)
	Keep(ctx context.Context, question Question, meaning []float32, answer Answer) error
	ForgetOld(ctx context.Context, mostInOnePlace int) error
}

// Similar is an answer to a question that looks alike.
type Similar struct {
	Question string
	Answer   Answer
}

// Cache finds answers, and writes new ones down beside the requests.
type Cache struct {
	store         Store
	models        Models
	longestSearch time.Duration
	restsTo       atomic.Int64 // the moment, in nanoseconds since 1970
	waiting       chan kept
	stop          context.CancelFunc
	finished      sync.WaitGroup
}

type kept struct {
	question Question
	answer   Answer
}

// Open returns a cache that works until Close. A search that takes longer than longestSearch is a miss.
func Open(store Store, models Models, longestSearch time.Duration) *Cache {
	ctx, stop := context.WithCancel(context.Background())
	cache := &Cache{store: store, models: models, longestSearch: longestSearch, waiting: make(chan kept, mostWaiting), stop: stop}
	cache.finished.Go(func() { cache.write(ctx) })
	return cache
}

// Close ends it. Answers that still wait are not kept.
func (cache *Cache) Close() {
	cache.stop()
	cache.finished.Wait()
}

// Find looks for an answer of one of these models. Whatever goes wrong is a miss.
func (cache *Cache) Find(ctx context.Context, question Question, policy Policy, models []string) (Answer, Result) {
	if time.Now().UnixNano() < cache.restsTo.Load() {
		return Answer{}, Missed
	}
	limited, stop := context.WithTimeout(ctx, cache.longestSearch)
	defer stop()
	answer, result, err := cache.search(limited, question, policy, models)
	if err != nil {
		if ctx.Err() == nil { // otherwise the caller has left, and nothing is wrong
			cache.rest("the cache did not answer", err)
		}
		return Answer{}, Missed
	}
	return answer, result
}

func (cache *Cache) search(ctx context.Context, question Question, policy Policy, models []string) (Answer, Result, error) {
	answer, isSame, isThere, err := cache.store.FindSame(ctx, question, policy.Lasts, models)
	if err != nil {
		return Answer{}, Missed, err
	}
	if isSame {
		return answer, SameWords, nil
	}
	if !isThere || question.isOnlySame {
		return Answer{}, Missed, nil
	}

	meaning, err := cache.models.Embed(ctx, question.Text)
	if err != nil {
		return Answer{}, Missed, err
	}
	similar, err := cache.store.FindSimilar(ctx, question, meaning, policy, models, mostCompared)
	if err != nil || len(similar) == 0 {
		return Answer{}, Missed, err
	}
	var others []string
	for _, one := range similar {
		others = append(others, one.Question)
	}
	sureness, err := cache.models.Compare(ctx, question.Text, others)
	if err != nil {
		return Answer{}, Missed, err
	}
	for position, sure := range sureness {
		if sure >= surelySame {
			return similar[position].Answer, OtherWords, nil
		}
	}
	return Answer{}, Missed, nil
}

func (cache *Cache) rest(what string, err error) {
	cache.restsTo.Store(time.Now().Add(restAfterFailure).UnixNano())
	slog.Warn(what+". Requests go to the models", "error", err)
}

// Keep writes an answer down for others. It never waits.
func (cache *Cache) Keep(question Question, answer Answer) {
	select {
	case cache.waiting <- kept{question, answer}:
	default: // too many wait already. One answer less is no harm
	}
}

func (cache *Cache) write(ctx context.Context) {
	tidy := time.NewTicker(tidyEvery)
	defer tidy.Stop()
	for {
		var err error
		select {
		case next := <-cache.waiting:
			err = cache.writeOne(ctx, next)
		case <-tidy.C:
			err = cache.store.ForgetOld(ctx, mostInOnePlace)
		case <-ctx.Done():
			return
		}
		if err != nil && !errors.Is(err, context.Canceled) {
			slog.Warn("the cache could not write", "error", err)
		}
	}
}

func (cache *Cache) writeOne(ctx context.Context, next kept) error {
	ctx, stop := context.WithTimeout(ctx, longestWrite)
	defer stop()
	meaning, err := cache.models.Embed(ctx, next.question.Text)
	if err != nil {
		return err
	}
	return cache.store.Keep(ctx, next.question, meaning, next.answer)
}
