package ingester

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/records"
)

// pretendDatabase keeps each record once, as the real one does. It refuses a delivery with the word "wrong" in it.
type pretendDatabase struct {
	lock       sync.Mutex
	has        map[string]bool
	deliveries []int // how many records each had
	isAway     bool
}

func newDatabase() *pretendDatabase { return &pretendDatabase{has: map[string]bool{}} }

func (database *pretendDatabase) save(_ context.Context, all []string) (added int, err error) {
	database.lock.Lock()
	defer database.lock.Unlock()
	if database.isAway {
		return 0, errors.New("away")
	}
	database.deliveries = append(database.deliveries, len(all))
	if strings.Contains(asList(all), "wrong") || strings.Contains(asList(all), "{}") {
		return 0, &Refusal{Code: "23514"}
	}
	for _, one := range all {
		if !database.has[one] {
			database.has[one] = true
			added++
		}
	}
	return added, nil
}

func (database *pretendDatabase) size() int {
	database.lock.Lock()
	defer database.lock.Unlock()
	return len(database.has)
}

func (database *pretendDatabase) setAway(isAway bool) {
	database.lock.Lock()
	defer database.lock.Unlock()
	database.isAway = isAway
}

func newRedis(t *testing.T) (*redis.Client, *miniredis.Miniredis) {
	t.Helper()
	server := miniredis.RunT(t)
	client := redis.NewClient(&redis.Options{Addr: server.Addr(), ContextTimeoutEnabled: true})
	t.Cleanup(func() { _ = client.Close() })
	return client, server
}

func put(t *testing.T, client *redis.Client, all ...string) {
	t.Helper()
	for _, one := range all {
		if err := client.XAdd(t.Context(), &redis.XAddArgs{Stream: "line", Values: []any{records.Field, one}}).Err(); err != nil {
			t.Fatal(err)
		}
	}
}

func moverFor(client *redis.Client, database *pretendDatabase, name string) *Mover {
	return &Mover{Redis: client, Stream: "line", AtOnce: 3, Us: name, Save: database.save}
}

// start lets a mover work until the test ends, or until the returned function is called.
func start(t *testing.T, mover *Mover) (stop func()) {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	stopped := make(chan struct{})
	go func() {
		mover.Move(ctx)
		close(stopped)
	}()
	stop = func() {
		cancel()
		<-stopped
	}
	t.Cleanup(stop)
	return stop
}

func eventually(t *testing.T, what string, isTrue func() bool) {
	t.Helper()
	for range 1000 {
		if isTrue() {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatalf("not after 10 seconds: %s", what)
}

func isEmpty(t *testing.T, client *redis.Client) func() bool {
	return func() bool {
		length, err := client.XLen(t.Context(), "line").Result()
		return err == nil && length == 0
	}
}

func readLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	before, log := slog.Default(), &bytes.Buffer{}
	slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
	t.Cleanup(func() { slog.SetDefault(before) })
	return log
}

func TestRecordsMoveInDeliveries(t *testing.T) {
	client, _ := newRedis(t)
	database := newDatabase()
	put(t, client, "1", "2", "3", "4", "5", "6", "7") // before the ingester has ever run
	start(t, moverFor(client, database, "one"))
	eventually(t, "the line is empty", isEmpty(t, client))
	put(t, client, "8")
	eventually(t, "the last one arrived", func() bool { return database.size() == 8 })
	eventually(t, "the line is empty", isEmpty(t, client))
	if got := fmt.Sprint(database.deliveries); got != "[3 3 1 1]" {
		t.Errorf("deliveries of %s", got)
	}
	if waiting, err := client.XPending(t.Context(), "line", group).Result(); err != nil || waiting.Count != 0 {
		t.Errorf("%+v is not acknowledged: %v", waiting, err)
	}
}

// After an outage many records wait. They must not come with a pause after each delivery: 40 of them would take 8 seconds.
func TestAFullDeliveryIsFollowedAtOnce(t *testing.T) {
	client, _ := newRedis(t)
	database := newDatabase()
	for number := range 120 {
		put(t, client, fmt.Sprint(number))
	}
	begin := time.Now()
	start(t, moverFor(client, database, "one"))
	eventually(t, "all have arrived", func() bool { return database.size() == 120 })
	if took := time.Since(begin); took > 5*time.Second {
		t.Errorf("it took %s", took)
	}
}

func TestADatabaseThatIsAwayLosesNothing(t *testing.T) {
	log := readLog(t)
	client, _ := newRedis(t)
	database := newDatabase()
	database.setAway(true)
	put(t, client, "1", "2", "3", "4")
	stop := start(t, moverFor(client, database, "one"))
	time.Sleep(1200 * time.Millisecond) // one attempt or two
	if length, _ := client.XLen(t.Context(), "line").Result(); length != 4 {
		t.Errorf("%d are left", length)
	}
	database.setAway(false)
	eventually(t, "the line is empty", isEmpty(t, client))
	stop()
	if database.size() != 4 || fmt.Sprint(database.deliveries) != "[3 1]" {
		t.Errorf("got %v in %v", database.has, database.deliveries)
	}
	if strings.Count(log.String(), "cannot be stored") != 1 || strings.Count(log.String(), "stored again") != 1 {
		t.Errorf("the log says %s", log)
	}
}

func TestALongOutageIsTwoLinesInTheLog(t *testing.T) {
	log := readLog(t)
	mover := &Mover{Stream: "line"}
	away := errors.New("away")
	var lines []int // in the log, after each attempt
	for _, err := range []error{nil, away, away, away, nil, nil} {
		mover.report(t.Context(), err)
		lines = append(lines, strings.Count(log.String(), "\n"))
	}
	if got := fmt.Sprint(lines); got != "[0 1 1 1 2 2]" {
		t.Errorf("%s lines after each attempt. The log says %s", got, log)
	}
}

func TestAWrongRecordIsPutAside(t *testing.T) {
	log := readLog(t)
	client, _ := newRedis(t)
	database := newDatabase()
	put(t, client, "1", "wrong", "3")
	if err := client.XAdd(t.Context(), &redis.XAddArgs{Stream: "line", Values: []any{"another field", "4"}}).Err(); err != nil {
		t.Fatal(err)
	}
	put(t, client, "5")
	stop := start(t, moverFor(client, database, "one"))
	eventually(t, "the line is empty", isEmpty(t, client))
	stop()
	if !database.has["1"] || !database.has["3"] || !database.has["5"] || len(database.has) != 3 {
		t.Errorf("got %v", database.has)
	}
	aside, err := client.XRange(t.Context(), Refused, "-", "+").Result()
	if err != nil || len(aside) != 2 {
		t.Fatalf("put aside: %v, %v", aside, err)
	}
	if got := aside[0].Values; got["from"] != "line" || got["reason"] != "23514" || got[records.Field] != "wrong" {
		t.Errorf("put aside: %v", got)
	}
	if got := aside[1].Values[records.Field]; got != "{}" {
		t.Errorf("of a record without its text, %v is put aside", got)
	}
	if !strings.Contains(log.String(), "never accept") {
		t.Errorf("the log says %s", log)
	}
}

// What one ingester has received and not finished, another one takes over. This one has crashed.
func TestTheWorkOfACrashedIngesterIsFinished(t *testing.T) {
	client, server := newRedis(t)
	database := newDatabase()
	put(t, client, "1", "2", "3", "4")
	crashed := moverFor(client, database, "one")
	for range 2 { // the first call creates the group
		if _, err := crashed.next(t.Context()); err != nil {
			t.Fatal(err)
		}
	}
	other := moverFor(client, database, "two")
	entries, err := other.next(t.Context())
	if err != nil || len(entries) != 1 || entries[0].Values[records.Field] != "4" {
		t.Fatalf("the other one takes only what is new: %v, %v", entries, err)
	}
	server.SetTime(time.Now().Add(abandonedAfter + time.Second))
	other.lookedForAbandoned = time.Now().Add(-abandonedAfter / 2) // it looks twice a minute
	if entries, err = other.next(t.Context()); err != nil || len(entries) != 3 || entries[0].Values[records.Field] != "1" {
		t.Errorf("after a minute: %v, %v", entries, err)
	}
}

func TestADeliveryIsFinishedBeforeWeStop(t *testing.T) {
	client, _ := newRedis(t)
	put(t, client, "1")
	begun, goOn := make(chan struct{}), make(chan struct{})
	mover := &Mover{Redis: client, Stream: "line", AtOnce: 3, Us: "one", Save: func(ctx context.Context, all []string) (int, error) {
		close(begun)
		<-goOn
		return len(all), ctx.Err()
	}}
	ctx, cancel := context.WithCancel(t.Context())
	stopped := make(chan struct{})
	go func() {
		mover.Move(ctx)
		close(stopped)
	}()
	<-begun
	cancel()
	close(goOn)
	<-stopped
	if !isEmpty(t, client)() {
		t.Error("it is still in the line")
	}
}

func TestRedisLosesEverything(t *testing.T) {
	client, server := newRedis(t)
	database := newDatabase()
	put(t, client, "1")
	start(t, moverFor(client, database, "one"))
	eventually(t, "the first arrived", func() bool { return database.size() == 1 })
	server.FlushAll()
	put(t, client, "2")
	eventually(t, "the second arrived", func() bool { return database.size() == 2 })
}

func TestOnlyTheDatabaseDecidesWhatIsWrong(t *testing.T) {
	client, _ := newRedis(t)
	database := newDatabase()
	database.save(t.Context(), []string{"1"})
	added, err := SaveOrRefuse(t.Context(), client, "x", database.save, []string{"1", "2", "wrong", "3"})
	if err != nil || added != 2 {
		t.Errorf("%d are new, %v", added, err)
	}
	database.isAway = true
	if _, err := SaveOrRefuse(t.Context(), client, "x", database.save, []string{"4"}); err == nil {
		t.Error("nobody was told that the database is away")
	}
	if length, _ := client.XLen(t.Context(), Refused).Result(); length != 1 {
		t.Errorf("%d are put aside", length)
	}

	// It goes away between two of them.
	calls := 0
	breaking := func(ctx context.Context, all []string) (int, error) {
		if calls++; calls == 1 {
			return 0, &Refusal{}
		}
		return 0, errors.New("away")
	}
	if _, err := SaveOrRefuse(t.Context(), client, "x", breaking, []string{"4", "5"}); err == nil || calls != 2 {
		t.Errorf("%d calls, %v", calls, err)
	}
}
