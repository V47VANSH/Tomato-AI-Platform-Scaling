package shared

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"log/slog"
	"time"

	"github.com/redis/go-redis/v9"
)

// longestLook is how long a request may wait to learn which model a conversation had. It costs less to change the model than
// to wait.
const longestLook = 50 * time.Millisecond

// ModelOf returns which model answered this conversation last, and false if nobody knows.
func (shared *Redis) ModelOf(ctx context.Context, conversation string) (string, bool) {
	ctx, cancel := context.WithTimeout(ctx, longestLook)
	defer cancel()
	model, err := shared.client.Get(ctx, placeOf(conversation)).Result()
	if err != nil && !errors.Is(err, redis.Nil) { // redis.Nil: there is no such entry
		slog.Debug("a conversation may change its model", "error", err)
	}
	return model, err == nil
}

// Remember notes which model answered.
func (shared *Redis) Remember(ctx context.Context, conversation, model string, lasts time.Duration) {
	ctx, cancel := context.WithTimeout(ctx, longestLook)
	defer cancel()
	if err := shared.client.Set(ctx, placeOf(conversation), model, lasts).Err(); err != nil {
		slog.Debug("a conversation may change its model", "error", err)
	}
}

// placeOf hides the name of the conversation, because a caller can write anything into it, also a phone number.
func placeOf(conversation string) string {
	digest := sha256.Sum256([]byte(conversation))
	return "tomato:conversation:" + hex.EncodeToString(digest[:])
}
