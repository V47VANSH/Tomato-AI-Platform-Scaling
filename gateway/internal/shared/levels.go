package shared

import (
	"context"
	"time"

	"github.com/redis/go-redis/v9"
)

// longestLookForLevel is longer than for a model, because without an answer a question may be refused.
const longestLookForLevel = 500 * time.Millisecond

const levelNoted = "tomato:level:"

// NoteLevel notes how sensitive the things with these names are. All levels stay side by side, so a lower one never
// replaces a higher one.
func (shared *Redis) NoteLevel(ctx context.Context, names []string, level string, lasts time.Duration) error {
	ctx, cancel := context.WithTimeout(ctx, longestLookForLevel)
	defer cancel()
	_, err := shared.client.Pipelined(ctx, func(all redis.Pipeliner) error {
		for _, name := range names {
			all.HSet(ctx, levelNoted+name, level, "")
			all.Expire(ctx, levelNoted+name, lasts)
		}
		return nil
	})
	return err
}

// NotedLevels returns all levels that somebody has noted for one of these names.
func (shared *Redis) NotedLevels(ctx context.Context, names []string) ([]string, error) {
	ctx, cancel := context.WithTimeout(ctx, longestLookForLevel)
	defer cancel()
	answers := make([]*redis.StringSliceCmd, len(names))
	_, err := shared.client.Pipelined(ctx, func(all redis.Pipeliner) error {
		for position, name := range names {
			answers[position] = all.HKeys(ctx, levelNoted+name)
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	var levels []string
	for _, answer := range answers {
		levels = append(levels, answer.Val()...)
	}
	return levels, nil
}
