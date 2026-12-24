package telemetry

import (
	"bytes"
	"log/slog"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	"github.com/alicebob/miniredis/v2"
	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/records"
)

func open(t *testing.T, length int) (*Queue, *miniredis.Miniredis) {
	t.Helper()
	server := miniredis.RunT(t)
	client := redis.NewClient(&redis.Options{Addr: server.Addr(), ContextTimeoutEnabled: true, MaxRetries: -1})
	t.Cleanup(func() { _ = client.Close() })
	return Open(client, length), server
}

// arrived returns the ids of the traces in Redis.
func arrived(t *testing.T, server *miniredis.Miniredis) []string {
	t.Helper()
	entries, err := server.Stream(records.TraceStream)
	if err != nil {
		return nil // there is no such line yet
	}
	var ids []string
	for _, entry := range entries {
		if entry.Values[0] != records.Field {
			t.Errorf("the field is %q", entry.Values[0])
		}
		_, rest, _ := strings.Cut(entry.Values[1], `"request_id":"`)
		id, _, _ := strings.Cut(rest, `"`)
		ids = append(ids, id)
	}
	return ids
}

func readLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	before, log := slog.Default(), &bytes.Buffer{}
	slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
	t.Cleanup(func() { slog.SetDefault(before) })
	return log
}

func TestTracesArriveWithoutClosing(t *testing.T) {
	queue, server := open(t, 100)
	defer queue.Close()
	queue.Add(records.Trace{RequestID: "a"})
	queue.Add(records.Trace{RequestID: "b"})
	for range 200 {
		if len(arrived(t, server)) == 2 {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Errorf("only %v arrived", arrived(t, server))
}

func TestManyRequestsAddAtOnce(t *testing.T) {
	log := readLog(t)
	queue, server := open(t, 2000)
	var all sync.WaitGroup
	for range 2*mostAtOnce + 1 {
		all.Go(func() { queue.Add(records.Trace{RequestID: "x"}) })
	}
	all.Wait()
	queue.Close()
	if number := len(arrived(t, server)); number != 2*mostAtOnce+1 {
		t.Errorf("%d arrived", number)
	}
	if log.Len() > 0 {
		t.Errorf("the log says %s", log)
	}
}

func TestTheOldestMakeRoom(t *testing.T) {
	log := readLog(t)
	queue, server := open(t, 2)
	for _, id := range []string{"a", "b", "c", "d", "e"} {
		queue.Add(records.Trace{RequestID: id})
	}
	queue.Close()
	if ids := strings.Join(arrived(t, server), ""); ids != "de" {
		t.Errorf("%s stayed", ids)
	}
	if !strings.Contains(log.String(), "traces=3") {
		t.Errorf("the log says %s", log)
	}
}

func TestWithoutRedisTracesAreDroppedAndCounted(t *testing.T) {
	log := readLog(t)
	queue, server := open(t, 100)
	server.SetError("OOM command not allowed when used memory > 'maxmemory'")
	for range 4 {
		queue.Add(records.Trace{})
	}
	queue.Close()
	if !strings.Contains(log.String(), "traces=4") {
		t.Errorf("the log says %s", log)
	}
}

// A queue whose sending does not run, so that the test decides when it does.
func still(t *testing.T) (*Queue, *miniredis.Miniredis) {
	t.Helper()
	queue, server := open(t, 100)
	queue.Close()
	return queue, server
}

func TestOurMemoryHasABorder(t *testing.T) {
	queue, _ := still(t)
	large := records.Trace{RequestID: strings.Repeat("x", 1<<20)}
	for range 20 {
		queue.Add(large)
	}
	if queue.size > mostWaiting || queue.size < mostWaiting-2<<20 || queue.dropped != 5 {
		t.Errorf("%d bytes wait, %d were dropped", queue.size, queue.dropped)
	}
	queue.sendWaiting()
	if queue.size != 0 || queue.waiting != nil {
		t.Errorf("%d bytes still wait", queue.size)
	}
	queue.Add(large)
	if queue.dropped != 5 {
		t.Error("there was room again")
	}
}

func TestOurMemoryCanBeFilledExactly(t *testing.T) {
	queue, _ := still(t)
	line, err := records.Trace{}.Line()
	if err != nil {
		t.Fatal(err)
	}
	queue.size = mostWaiting - len(line)
	if queue.Add(records.Trace{}); queue.dropped != 0 || queue.size != mostWaiting {
		t.Errorf("there was room for one: %d dropped", queue.dropped)
	}
	if queue.Add(records.Trace{}); queue.dropped != 1 {
		t.Error("there was no room for another")
	}
}

func TestATraceThatIsNoJSONIsCounted(t *testing.T) {
	log := readLog(t)
	queue, _ := still(t)
	queue.Add(records.Trace{Request: []byte("{")})
	if queue.dropped != 1 || queue.waiting != nil || !strings.Contains(log.String(), "not valid JSON") {
		t.Errorf("dropped %d; the log says %s", queue.dropped, log)
	}
}

func TestTheLogIsNotFilledWithDroppedTraces(t *testing.T) {
	log := readLog(t)
	queue, _ := still(t)
	report := func(dropped int64) {
		queue.dropped += dropped
		queue.report(time.Hour)
	}
	report(0)
	report(1)
	report(2)
	report(3)
	if strings.Count(log.String(), "traces=") != 1 || queue.dropped != 5 {
		t.Errorf("the log says %s; %d are left", log, queue.dropped)
	}
	queue.reportedAt = time.Now().Add(-time.Hour)
	report(0)
	if !strings.Contains(log.String(), "traces=5") || queue.dropped != 0 {
		t.Errorf("an hour later the log says %s", log)
	}
}

// In synctest the clock stands still, so this is one hour to the nanosecond on every system.
func TestDroppedTracesAreReportedAfterExactlyOneHour(t *testing.T) {
	log := readLog(t)
	synctest.Test(t, func(t *testing.T) {
		queue := &Queue{dropped: 7, reportedAt: time.Now()}
		time.Sleep(time.Hour - time.Nanosecond)
		if queue.report(time.Hour); log.Len() > 0 {
			t.Errorf("too early, the log says %s", log)
		}
		time.Sleep(time.Nanosecond)
		if queue.report(time.Hour); !strings.Contains(log.String(), "traces=7") {
			t.Errorf("an hour later the log says %s", log)
		}
	})
}
