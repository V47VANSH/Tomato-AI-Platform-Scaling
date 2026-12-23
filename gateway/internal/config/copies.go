package config

import (
	"context"
	"encoding/json/v2"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"time"

	"tomato-ai-platform/gateway/internal/sealed"
)

// longestCopy is how long we wait for the copy in Redis.
const longestCopy = 2 * time.Second

// Copies are the settings outside our memory. A gateway that starts while the control plane is down begins with one.
type Copies struct {
	// Box opens and seals them.
	Box *sealed.Box

	// FromRedis reads the copy that the control plane keeps there.
	FromRedis func(ctx context.Context) ([]byte, error)

	// File is our own copy on disk, for the case that Redis is down too.
	File string
}

// AddCopies makes the store keep and use copies. Call it before the store is used.
func (store *Store) AddCopies(copies Copies) {
	store.copies = &copies
}

// startWithCopy gives a gateway without settings the ones from a copy. One that has settings keeps them: they are newer.
func (store *Store) startWithCopy(ctx context.Context) {
	if store.copies == nil || store.Current() != nil {
		return
	}
	if err := store.useCopy(ctx); err != nil {
		slog.Warn("there is no usable copy of the settings", "error", err)
	}
}

// useCopy takes the copy in Redis, or else our own on disk, which can be older.
func (store *Store) useCopy(ctx context.Context) error {
	ctx, stop := context.WithTimeout(ctx, longestCopy)
	defer stop()

	fromRedis, err := store.copies.FromRedis(ctx)
	if err == nil {
		err = store.useSealed(fromRedis, "redis")
	}
	if err == nil {
		return nil
	}
	fromDisk, errDisk := os.ReadFile(store.copies.File)
	if errDisk == nil {
		errDisk = store.useSealed(fromDisk, "disk")
	}
	if errDisk == nil {
		return nil
	}
	return errors.Join(fmt.Errorf("the copy in Redis: %w", err), fmt.Errorf("the copy on disk: %w", errDisk))
}

func (store *Store) useSealed(copied []byte, place string) error {
	text, err := store.copies.Box.Open(copied)
	if err != nil {
		return err
	}
	document, err := ReadDocument(text)
	if err != nil {
		return err
	}
	if err := store.Use(document); err != nil {
		return err
	}
	slog.Warn("the control plane cannot be reached, so the settings come from a copy", "place", place, "version", document.Version)
	return nil
}

// saveCopy writes the settings to our own disk. A failure is no reason to stop: we have them in memory.
func (store *Store) saveCopy(document Document) {
	if store.copies == nil {
		return
	}
	text, err := json.Marshal(document)
	if err == nil {
		err = replaceFile(store.copies.File, store.copies.Box.Seal(text))
	}
	if err != nil {
		slog.Warn("the settings could not be copied to the disk", "error", err)
	}
}

// replaceFile never leaves half a file: it writes a new one beside it and then gives it the name of the old one.
func replaceFile(name string, content []byte) error {
	if err := os.MkdirAll(filepath.Dir(name), 0o700); err != nil { // 700: only our own user may enter
		return err
	}
	unfinished := name + ".new"
	if err := os.WriteFile(unfinished, content, 0o600); err != nil {
		return err
	}
	return os.Rename(unfinished, name)
}
