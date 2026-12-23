package config

import (
	"context"
	"log/slog"
	"time"
)

const (
	askEvery = 10 * time.Second

	// askWithoutSettingsEvery is for the start. A gateway without settings cannot serve anybody.
	askWithoutSettingsEvery = time.Second
)

// KeepCurrent asks for newer settings until ctx ends: at once when something arrives from changed, and every ten seconds
// in case such a message got lost. changed may be nil; then only the time counts, because nothing ever arrives from nil.
func (store *Store) KeepCurrent(ctx context.Context, changed <-chan struct{}) {
	for {
		if err := store.Refresh(ctx); err != nil && ctx.Err() == nil {
			slog.Warn("newer settings could not be fetched", "error", err)
			store.startWithCopy(ctx)
		}
		wait := askEvery
		if store.Current() == nil {
			wait = askWithoutSettingsEvery
		}
		select {
		case <-changed:
		case <-time.After(wait):
		case <-ctx.Done():
			return
		}
	}
}
