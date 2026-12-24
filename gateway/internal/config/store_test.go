package config

import (
	"context"
	"errors"
	"sync"
	"testing"
	"testing/synctest"
	"time"
)

// pretendSource answers after a while with whatever it holds at the moment it is asked.
type pretendSource struct {
	lock     sync.Mutex
	document Document
	err      error
	delay    time.Duration
	asked    []string // the version that the gateway had, for each question
}

func (source *pretendSource) FetchSettings(ctx context.Context, knownVersion string) (*Document, error) {
	source.lock.Lock()
	source.asked = append(source.asked, knownVersion)
	document, err, delay := source.document, source.err, source.delay
	source.lock.Unlock()

	select {
	case <-time.After(delay):
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	if err != nil || document.Version == knownVersion {
		return nil, err
	}
	return &document, nil
}

func (source *pretendSource) change(change func()) {
	source.lock.Lock()
	defer source.lock.Unlock()
	change()
}

// questions returns how often it was asked.
func (source *pretendSource) questions() int {
	source.lock.Lock()
	defer source.lock.Unlock()
	return len(source.asked)
}

func newExampleStore(t *testing.T) (*Store, *pretendSource) {
	t.Helper()
	source := &pretendSource{document: readExample(t)}
	return NewStore(source, prepareWithAllKeys), source
}

// withNewKey is the example after somebody made one more key.
func withNewKey(t *testing.T, hash string) Document {
	document := readExample(t)
	document.Version = "version with " + hash
	key := document.Keys[0]
	key.Hash = hash
	document.Keys = append(document.Keys, key)
	return document
}

func TestAKnownKeyNeedsNoQuestion(t *testing.T) {
	store, source := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	key, settings, err := store.FindKey(t.Context(), realKey)
	if err != nil || key == nil || settings != store.Current() {
		t.Errorf("got %v, %v, %v", key, settings, err)
	}
	if source.questions() != 1 {
		t.Errorf("the source was asked %d times", source.questions())
	}
}

func TestAKeyMadeAMomentAgoIsFound(t *testing.T) {
	store, source := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	source.change(func() { source.document = withNewKey(t, "new") })

	key, settings, err := store.FindKey(t.Context(), "new")

	if err != nil || key == nil || settings.Version != "version with new" {
		t.Errorf("got %v, %v, %v", key, settings, err)
	}
	if source.asked[1] != version {
		t.Errorf("we said that we have version %q", source.asked[1])
	}
}

func TestSomebodyWhoJoinedAMomentAgoIsFound(t *testing.T) {
	store, source := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	newer := readExample(t)
	newer.Version = "newer"
	newer.Members[1].PersonID = "new"
	newer.PassKeys = append(newer.PassKeys, PassKeyDocument{ID: "new", PublicKey: newer.PassKeys[0].PublicKey})
	source.change(func() { source.document = newer })

	if key, err := store.FindPassKey(t.Context(), "81ebc23c"); key == nil || err != nil || source.questions() != 1 {
		t.Errorf("a key we know: got %v and %v after %d questions", key, err, source.questions())
	}
	if key, err := store.FindPassKey(t.Context(), "new"); key == nil || err != nil {
		t.Errorf("a signing key that is new: got %v and %v", key, err)
	}
	member, settings, err := store.FindMember(t.Context(), testTeam, "new")
	if err != nil || member == nil || settings.Version != "newer" || source.questions() != 2 {
		t.Errorf("got %v, %v, %v after %d questions", member, settings, err, source.questions())
	}
	if stranger, settings, err := store.FindMember(t.Context(), testTeam, "nobody"); stranger != nil || settings == nil || err != nil {
		t.Errorf("got %v, %v, %v", stranger, settings, err)
	}
}

func TestAKeyThatDoesNotExistIsNotAnError(t *testing.T) {
	store, _ := newExampleStore(t)
	key, settings, err := store.FindKey(t.Context(), "invented")
	if key != nil || settings == nil || err != nil {
		t.Errorf("got %v, %v, %v", key, settings, err)
	}
}

func TestAKeyThatCannotBeCheckedIsAnError(t *testing.T) {
	store, source := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	broken := errors.New("no connection")
	source.change(func() { source.err = broken })

	if _, _, err := store.FindKey(t.Context(), "new"); !errors.Is(err, broken) {
		t.Errorf("got %v", err)
	}
	if key, _, err := store.FindKey(t.Context(), realKey); key == nil || err != nil {
		t.Error("a key we know must still work")
	}
}

func TestManyCallersShareAQuestion(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store, source := newExampleStore(t)
		source.delay = 100 * time.Millisecond

		var callers sync.WaitGroup
		ask := func(hash string) {
			callers.Go(func() {
				if key, _, err := store.FindKey(t.Context(), hash); key == nil || err != nil {
					t.Errorf("the key %q: got %v and %v", hash, key, err)
				}
			})
		}
		ask(realKey)
		synctest.Wait() // until the first question is on its way
		// Its answer is already decided. A key that is made now needs a second question.
		source.change(func() { source.document = withNewKey(t, "new") })
		for range 50 {
			ask("new")
		}
		callers.Wait()

		if source.questions() != 2 {
			t.Errorf("the source was asked %d times, for 51 callers", source.questions())
		}
	})
}

func TestAfterAQuestionTheNextOneStartsAfresh(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store, source := newExampleStore(t)
		for range 3 {
			if err := store.Refresh(t.Context()); err != nil {
				t.Fatal(err)
			}
			synctest.Wait()
		}
		if source.questions() != 3 {
			t.Errorf("the source was asked %d times", source.questions())
		}
	})
}

func TestTheSourceHasTwoSeconds(t *testing.T) {
	for _, testCase := range []struct {
		delay time.Duration
		works bool
	}{{longestFetch - time.Millisecond, true}, {longestFetch + time.Millisecond, false}} {
		synctest.Test(t, func(t *testing.T) {
			store, source := newExampleStore(t)
			source.delay = testCase.delay
			begin := time.Now()
			err := store.Refresh(t.Context())
			if (err == nil) != testCase.works {
				t.Errorf("after %s: got %v", testCase.delay, err)
			}
			if time.Since(begin) > longestFetch {
				t.Errorf("a caller waited %s", time.Since(begin))
			}
		})
	}
}

func TestACallerWhoLeavesDoesNotDisturbTheOthers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		store, source := newExampleStore(t)
		source.delay = time.Second
		impatient, leave := context.WithCancelCause(t.Context())
		gone := errors.New("the caller hung up")

		var callers sync.WaitGroup
		callers.Go(func() {
			if err := store.Refresh(impatient); !errors.Is(err, gone) {
				t.Errorf("the one who left got %v", err)
			}
		})
		callers.Go(func() {
			if err := store.Refresh(t.Context()); err != nil {
				t.Errorf("the one who stayed got %v", err)
			}
		})
		synctest.Wait()
		leave(gone)
		callers.Wait()
		time.Sleep(longestFetch) // the question of the one who left still ends by itself
	})
}

func TestBadSettingsNeverReplaceGoodOnes(t *testing.T) {
	store, source := newExampleStore(t)
	if err := store.Refresh(t.Context()); err != nil {
		t.Fatal(err)
	}
	bad := readExample(t)
	bad.Version = "bad"
	bad.Models[0].Provider = "nobody"
	source.change(func() { source.document = bad })

	if err := store.Refresh(t.Context()); err != nil {
		t.Errorf("whoever waited got %v", err)
	}
	if store.Current().Version != version {
		t.Errorf("version %s is in use", store.Current().Version)
	}
}

func TestBadSettingsAtTheStart(t *testing.T) {
	store, source := newExampleStore(t)
	source.document.Models[0].Provider = "nobody"
	if _, _, err := store.FindKey(t.Context(), realKey); !errors.Is(err, ErrNoSettings) {
		t.Errorf("got %v", err)
	}
	if store.Current() != nil {
		t.Error("it uses the bad settings")
	}
}
