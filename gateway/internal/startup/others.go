package startup

import (
	"context"
	"fmt"
	"path/filepath"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/sealed"
	"tomato-ai-platform/gateway/internal/shared"
)

// connectOthers connects us with the control plane and the other gateways: new settings arrive at once, copies of them
// survive when the control plane is down, and what one gateway learns about a broken model reaches all.
//
// None of it is needed to serve requests, so a Redis that is down is no error here. A wrong key is one.
func connectOthers(ctx context.Context, settings Settings, redis *shared.Redis, store *config.Store, requests *pipeline.Pipeline) error {
	box, err := sealed.NewBox(settings.EncryptionKey)
	if err != nil {
		return fmt.Errorf("TOMATO_ENCRYPTION_KEY: %w", err)
	}

	store.AddCopies(config.Copies{
		Box:       box,
		FromRedis: redis.ReadSettingsCopy,
		File:      filepath.Join(settings.StateFolder, "settings.sealed"),
	})
	requests.TellOthers(redis.TellBroken)

	changed := make(chan struct{}, 1) // with room for one sign, so that nobody waits to leave it
	go store.KeepCurrent(ctx, changed)
	go redis.Send(ctx)
	go redis.Listen(ctx, changed, requests.HearBroken)
	return nil
}
