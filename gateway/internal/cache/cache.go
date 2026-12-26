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

	// restAfterFailure is how long nobody asks the database, or our models, after one of them did not answer. So not every
	// request waits for nothing.
	restAfterFailure = time.Second

	// surelySame is what the judge must say at least. Of 95 pairs that look alike and ask something else, it gave none more
	// than 0.13 (platform/services/embedder/tests/same_question).
	surelySame = 0.9

	// mostSearching is how many searches ask our models at the same moment. The others are a miss at once: the models have few
	// cores, and with many callers a queue there would take longer than it saves.
	mostSearching = 1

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
	// Compare says how sure it is that both ask the same, from 0 to 1.
	Compare(ctx context.Context, question, other string) (float64, error)
}

// Store keeps the answers. *Database does.
type Store interface {
	// FindSame prefers an answer to the same words. isThere is false if there is no answer in this place at all.
	FindSame(ctx context.Context, question Question, lasts time.Duration, models []string) (answer Answer, isSame, isThere bool, err error)
	// FindMostSimilar: isThere is false if no question is similar enough.
	FindMostSimilar(ctx context.Context, question Question, meaning []float32, policy Policy, models []string) (found Similar, isThere bool, err error)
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
	searching     chan struct{}
	storeRests    pause // then nobody asks the cache at all
	modelsRest    pause // then only the same question again is found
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
	cache := &Cache{store: store, models: models, longestSearch: longestSearch, searching: make(chan struct{}, mostSearching), waiting: make(chan kept, mostWaiting), stop: stop}
	cache.finished.Go(func() { cache.write(ctx) })
	return cache
}

// Close ends it. Answers that still wait are not kept.
func (cache *Cache) Close() {
	cache.stop()
	cache.finished.Wait()
}

// Find looks for an answer of one of these models. Whatever goes wrong is a miss. It writes into the question what Keep can use.
func (cache *Cache) Find(ctx context.Context, question *Question, policy Policy, models []string) (Answer, Result) {
	if cache.storeRests.isOn() {
		return Answer{}, Missed
	}
	limited, stop := context.WithTimeout(ctx, cache.longestSearch)
	defer stop()
	answer, isSame, isThere, err := cache.store.FindSame(limited, *question, policy.Lasts, models)
	switch {
	case err != nil:
		if ctx.Err() == nil { // otherwise the caller has left, and nothing is wrong
			cache.storeRests.begin("the cache did not answer", err)
		}
		return Answer{}, Missed
	case isSame:
		return answer, SameWords
	case !isThere || question.isOnlySame || cache.modelsRest.isOn():
		return Answer{}, Missed
	}
	answer, isFound, err := cache.findOtherWords(limited, question, policy, models)
	if err != nil && ctx.Err() == nil {
		cache.modelsRest.begin("our small models did not answer the cache", err)
	}
	if !isFound {
		return Answer{}, Missed
	}
	return answer, OtherWords
}

// findOtherWords looks for a question that means the same.
func (cache *Cache) findOtherWords(ctx context.Context, question *Question, policy Policy, models []string) (answer Answer, isFound bool, err error) {
	select {
	case cache.searching <- struct{}{}:
		defer func() { <-cache.searching }()
	default:
		return Answer{}, false, nil
	}
	question.meaning, err = cache.models.Embed(ctx, question.Text)
	if err != nil {
		return Answer{}, false, err
	}
	// Only the most similar one. When two questions ask the same, the right one is nearly always in the first place: with our
	// pairs, comparing three found nothing more (platform/services/embedder/tests/same_question).
	similar, isThere, err := cache.store.FindMostSimilar(ctx, *question, question.meaning, policy, models)
	if err != nil || !isThere {
		return Answer{}, false, err
	}
	sure, err := cache.models.Compare(ctx, question.Text, similar.Question)
	if err != nil || sure < surelySame {
		return Answer{}, false, err
	}
	return similar.Answer, true, nil
}

// pause is a time in which nobody asks a part that has failed.
type pause struct {
	endsAt atomic.Int64 // in nanoseconds since 1970
}

func (pause *pause) isOn() bool { return time.Now().UnixNano() < pause.endsAt.Load() }

func (pause *pause) begin(what string, err error) {
	pause.endsAt.Store(time.Now().Add(restAfterFailure).UnixNano())
	slog.Warn(what+". Requests go to the models of the providers", "error", err)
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
	meaning := next.question.meaning
	if meaning == nil {
		var err error
		if meaning, err = cache.models.Embed(ctx, next.question.Text); err != nil {
			return err
		}
	}
	return cache.store.Keep(ctx, next.question, meaning, next.answer)
}
