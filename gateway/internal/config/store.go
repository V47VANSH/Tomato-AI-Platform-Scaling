package config

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"sync"
	"sync/atomic"
	"time"
)

// Source is where new settings come from: the control plane.
type Source interface {
	// FetchSettings returns nil without an error if the newest version is the one we have already.
	FetchSettings(ctx context.Context, knownVersion string) (*Document, error)
}

// longestFetch is short, because callers with a new key wait for it.
const longestFetch = 2 * time.Second

// ErrNoSettings means that the gateway has just started and nobody could give it settings yet.
var ErrNoSettings = errors.New("the gateway has no settings yet")

// Store holds the newest settings and replaces them when there are newer ones.
type Store struct {
	source  Source
	prepare func(Document) (*Settings, error)
	copies  *Copies // nil if there are none

	// An atomic.Pointer can be read by thousands of requests while it is replaced, without a lock.
	current atomic.Pointer[Settings]

	lock    sync.Mutex
	running *fetch
	next    *fetch // for those who came after the running one was sent
}

// fetch is one question to the source. Everybody who waits for it gets the same result.
type fetch struct {
	done chan struct{} // closed at the end. Reading from a closed channel never waits, so all who wait go on together
	err  error
}

// NewStore returns a store without settings.
func NewStore(source Source, prepare func(Document) (*Settings, error)) *Store {
	return &Store{source: source, prepare: prepare}
}

// Current returns the newest settings that we have, or nil right after the start.
func (store *Store) Current() *Settings {
	return store.current.Load()
}

// Use takes over settings from a copy, when the source cannot be reached at the start.
func (store *Store) Use(document Document) error {
	settings, err := store.prepare(document)
	if err != nil {
		return err
	}
	store.current.Store(settings)
	return nil
}

// FindKey returns the key and the settings it was found in, or a nil key if it does not exist.
func (store *Store) FindKey(ctx context.Context, hash string) (*Key, *Settings, error) {
	return find(ctx, store, func(settings *Settings) *Key { return settings.FindKey(hash) })
}

// FindMember returns what a person may do in a team, or nil if they are not in it.
func (store *Store) FindMember(ctx context.Context, team, person string) (*Key, *Settings, error) {
	return find(ctx, store, func(settings *Settings) *Key { return settings.FindMember(team, person) })
}

// FindAgent returns what an agent may do, or nil if there is none or it is switched off.
func (store *Store) FindAgent(ctx context.Context, id string) (*Key, *Settings, error) {
	return find(ctx, store, func(settings *Settings) *Key { return settings.FindAgent(id) })
}

// FindPassKey returns the key that checks a pass, or nil if it does not exist.
func (store *Store) FindPassKey(ctx context.Context, id string) (*PassKey, error) {
	key, _, err := find(ctx, store, func(settings *Settings) *PassKey { return settings.FindPassKey(id) })
	return key, err
}

// find returns what "look" finds, and the settings it was found in. The [T any] is a type that each caller chooses, like a
// TypeVar in Python.
//
// What we do not know may have been made a moment ago. So we first ask the source whether there are newer settings. If it
// cannot be asked, that is an error: we never call a key wrong that we could not check.
func find[T any](ctx context.Context, store *Store, look func(*Settings) *T) (*T, *Settings, error) {
	if settings := store.Current(); settings != nil {
		if found := look(settings); found != nil {
			return found, settings, nil
		}
	}
	if err := store.Refresh(ctx); err != nil {
		return nil, nil, err
	}
	settings := store.Current()
	return look(settings), settings, nil
}

// Refresh asks the source for newer settings and waits for the result.
//
// Only one question is on its way at any time, however many callers there are. Who comes while one is running needs the
// next one: the running one may have been answered before the caller's key was made. All who wait for the next one share it.
func (store *Store) Refresh(ctx context.Context) error {
	mine := store.join()
	select { // waits for whichever happens first
	case <-mine.done:
		return mine.err
	case <-ctx.Done():
		return context.Cause(ctx)
	}
}

// join returns a question that is asked after this moment, and never one that is already on its way.
func (store *Store) join() *fetch {
	store.lock.Lock()
	defer store.lock.Unlock()
	if store.running == nil {
		store.running = newFetch()
		go store.run(store.running)
		return store.running
	}
	if store.next == nil {
		store.next = newFetch()
	}
	return store.next
}

func newFetch() *fetch {
	return &fetch{done: make(chan struct{})}
}

// run asks one question after the other, until nobody waits for another one.
func (store *Store) run(question *fetch) {
	for question != nil {
		question.err = store.ask()
		close(question.done)

		store.lock.Lock()
		question = store.next
		store.running, store.next = question, nil
		store.lock.Unlock()
	}
}

// ask has its own time limit and not that of a caller, because others wait for the same result.
func (store *Store) ask() error {
	ctx, stop := context.WithTimeout(context.Background(), longestFetch)
	defer stop()

	known := ""
	if settings := store.Current(); settings != nil {
		known = settings.Version
	}
	document, err := store.source.FetchSettings(ctx, known)
	if err != nil {
		return fmt.Errorf("the newest settings could not be fetched: %w", err)
	}
	if document == nil {
		return nil
	}
	if err := store.Use(*document); err != nil {
		// Not the fault of whoever waits: they get an answer from the last good settings.
		slog.Error("new settings are refused, the last good ones stay", "error", err)
		if known == "" {
			return ErrNoSettings
		}
		return nil
	}
	slog.Info("new settings are in use", "version", document.Version)
	store.saveCopy(*document)
	return nil
}
