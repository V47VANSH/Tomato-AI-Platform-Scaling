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
// None of it is needed to serve requests, so a Redis that is down is no error here. A wrong address or key is one.
func connectOthers(ctx context.Context, settings Settings, store *config.Store, requests *pipeline.Pipeline) (disconnect func(), err error) {
	box, err := sealed.NewBox(settings.EncryptionKey)
	if err != nil {
		return nil, fmt.Errorf("TOMATO_ENCRYPTION_KEY: %w", err)
	}
	redis, err := shared.Connect(settings.Redis)
	if err != nil {
		// Without the error itself: it repeats the address, and that can hold a password.
		return nil, fmt.Errorf("REDIS_LIMITS_URL is not an address such as %s", defaultRedis)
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
	return func() { _ = redis.Close() }, nil
}
