package ingester

import (
	"context"
	"errors"
	"log/slog"
	"strings"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/records"
)

const (
	// group is one name for all ingesters. Redis gives each record to one of them.
	group = "ingester"

	// collectFor lets a few records come together, so that a quiet hour does not need a transaction for each.
	collectFor = 200 * time.Millisecond

	longestLook = time.Second // for the next record, if there is none

	// abandonedAfter is when we take over what another ingester has received and not finished. It has probably crashed.
	abandonedAfter = time.Minute

	pauseAfterError = time.Second

	// Refused is the line in Redis for records that the database will never accept. Somebody has to look at them.
	Refused     = "tomato:stream:refused"
	mostRefused = 10_000
)

// Save writes records into the database, all or none, and returns how many were new.
type Save func(ctx context.Context, all []string) (added int, err error)

// Mover brings the records of one line in Redis into the database. It takes them out of the line only afterwards, so a
// record can come twice, and is never lost. The database knows which ones it has.
type Mover struct {
	Redis  *redis.Client
	Stream string
	AtOnce int64 // records in one transaction
	Us     string
	Save   Save

	lookedForAbandoned time.Time
	isFailing          bool
}

// Move works until ctx ends.
func (mover *Mover) Move(ctx context.Context) {
	var entries []redis.XMessage // received and not stored yet
	for ctx.Err() == nil {
		var err error
		if len(entries) == 0 {
			entries, err = mover.next(ctx)
		}
		isFull := int64(len(entries)) == mover.AtOnce
		if len(entries) > 0 {
			err = mover.store(context.WithoutCancel(ctx), entries) // also while we stop, or they wait a minute for somebody else
		}
		mover.report(ctx, err)
		switch {
		case err != nil:
			pause(ctx, pauseAfterError) // and then the same ones again
			continue
		case !isFull:
			pause(ctx, collectFor)
		}
		entries = nil
	}
}

// next returns the records of an ingester that crashed, or else new ones. None is no error.
func (mover *Mover) next(ctx context.Context) ([]redis.XMessage, error) {
	if time.Since(mover.lookedForAbandoned) >= abandonedAfter/2 {
		abandoned, _, err := mover.Redis.XAutoClaim(ctx, &redis.XAutoClaimArgs{
			Stream: mover.Stream, Group: group, Consumer: mover.Us, MinIdle: abandonedAfter, Start: "0", Count: mover.AtOnce,
		}).Result()
		if err != nil {
			return nil, mover.beginGroup(ctx, err)
		}
		if len(abandoned) > 0 {
			return abandoned, nil
		}
		mover.lookedForAbandoned = time.Now()
	}

	streams, err := mover.Redis.XReadGroup(ctx, &redis.XReadGroupArgs{
		Streams: []string{mover.Stream, ">"}, Group: group, Consumer: mover.Us, Count: mover.AtOnce, Block: longestLook,
	}).Result()
	if errors.Is(err, redis.Nil) { // nothing new
		return nil, nil
	}
	if err != nil {
		return nil, mover.beginGroup(ctx, err)
	}
	return streams[0].Messages, nil
}

// beginGroup is for a new Redis, and for one that has lost everything.
func (mover *Mover) beginGroup(ctx context.Context, err error) error {
	if !redis.HasErrorPrefix(err, "NOGROUP") {
		return err
	}
	err = mover.Redis.XGroupCreateMkStream(ctx, mover.Stream, group, "0").Err() // "0": also what waits already
	if redis.HasErrorPrefix(err, "BUSYGROUP") {
		return nil // another ingester was quicker
	}
	return err
}

func (mover *Mover) store(ctx context.Context, entries []redis.XMessage) error {
	ids, all := make([]string, 0, len(entries)), make([]string, 0, len(entries))
	for _, entry := range entries {
		text, _ := entry.Values[records.Field].(string)
		if text == "" {
			text = "{}" // a record without anything, which the database refuses. Without it, nobody would hear about this one
		}
		ids, all = append(ids, entry.ID), append(all, text)
	}
	if _, err := SaveOrRefuse(ctx, mover.Redis, mover.Stream, mover.Save, all); err != nil {
		return err
	}
	_, err := mover.Redis.TxPipelined(ctx, func(both redis.Pipeliner) error {
		both.XAck(ctx, mover.Stream, group, ids...)
		both.XDel(ctx, mover.Stream, ids...)
		return nil
	})
	return err
}

// SaveOrRefuse saves records. If the database refuses them, it saves one by one, and puts the wrong ones aside: one wrong
// record must not hold up all others for ever. An error means that we can only try again.
func SaveOrRefuse(ctx context.Context, client *redis.Client, from string, save Save, all []string) (added int, err error) {
	added, err = save(ctx, all)
	refusal, isRefused := errors.AsType[*Refusal](err)
	if !isRefused {
		return added, err
	}
	if len(all) > 1 {
		added = 0
		for _, one := range all {
			number, err := SaveOrRefuse(ctx, client, from, save, []string{one})
			if err != nil {
				return added, err
			}
			added += number
		}
		return added, nil
	}
	slog.Error("the database will never accept this record. It is put aside", "from", from, "aside", Refused, "reason", refusal.Code)
	return 0, client.XAdd(ctx, &redis.XAddArgs{
		Stream: Refused, MaxLen: mostRefused, Values: []any{"from", from, "reason", refusal.Code, records.Field, all[0]},
	}).Err()
}

// report tells the log when something begins to fail and when it works again, and not every second in between.
func (mover *Mover) report(ctx context.Context, err error) {
	switch {
	case ctx.Err() != nil: // we are stopping
	case err != nil && !mover.isFailing:
		slog.Error("records cannot be stored. They wait in Redis", "stream", mover.Stream, "error", err)
		mover.isFailing = true
	case err == nil && mover.isFailing:
		slog.Info("records are stored again", "stream", mover.Stream)
		mover.isFailing = false
	}
}

func pause(ctx context.Context, duration time.Duration) {
	select {
	case <-time.After(duration):
	case <-ctx.Done():
	}
}

// asList makes one JSON list of many records.
func asList(all []string) string {
	return "[" + strings.Join(all, ",") + "]"
}
