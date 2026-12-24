// Package telemetry sends the trace of each request on its way to the database.
//
// A trace helps to understand, and nothing depends on it. So when there are too many, or Redis is away, traces are dropped
// and counted, and no request ever waits for one (docs/decisions/0026).
package telemetry

import (
	"context"
	"log/slog"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/records"
)

const (
	sendEvery = 200 * time.Millisecond

	// mostWaiting is what may wait in our memory. Usually it is a few KB.
	mostWaiting = 16 << 20 // 16 MB

	// mostAtOnce is how many traces go to Redis in one message.
	mostAtOnce = 200

	longestSend = 2 * time.Second

	// reportEvery: one line in the log about dropped traces is enough for a minute.
	reportEvery = time.Minute
)

// Queue takes traces from any number of requests at the same time.
type Queue struct {
	redis  redis.UniversalClient
	length int64 // how many traces may wait in Redis for the ingester

	// lock protects the three fields below it.
	lock    sync.Mutex
	waiting [][]byte
	size    int // of them together, in bytes
	dropped int64

	reportedAt time.Time // only the goroutine of send uses it

	stop    chan struct{}
	stopped chan struct{}
}

// Open returns a queue that sends until Close.
func Open(redis redis.UniversalClient, length int) *Queue {
	queue := &Queue{redis: redis, length: int64(length), stop: make(chan struct{}), stopped: make(chan struct{})}
	go queue.send()
	return queue
}

// Add takes a trace and never waits.
func (queue *Queue) Add(trace records.Trace) {
	text, err := trace.Line()
	if err != nil {
		slog.Error("a trace is not valid JSON", "request_id", trace.RequestID, "error", err)
	}
	queue.lock.Lock()
	defer queue.lock.Unlock()
	if err != nil || queue.size+len(text) > mostWaiting {
		queue.dropped++
		return
	}
	queue.waiting = append(queue.waiting, text)
	queue.size += len(text)
}

// Close sends the last traces. Call it when no request is open any more.
func (queue *Queue) Close() {
	close(queue.stop)
	<-queue.stopped
}

// send runs beside the requests until Close.
func (queue *Queue) send() {
	defer close(queue.stopped)
	next := time.NewTicker(sendEvery)
	defer next.Stop()
	for {
		select {
		case <-next.C:
			queue.sendWaiting()
			queue.report(reportEvery)
		case <-queue.stop:
			queue.sendWaiting()
			queue.report(0)
			return
		}
	}
}

func (queue *Queue) sendWaiting() {
	queue.lock.Lock()
	traces := queue.waiting
	queue.waiting, queue.size = nil, 0
	queue.lock.Unlock()

	for len(traces) > 0 {
		number := min(len(traces), mostAtOnce)
		dropped := queue.sendSome(traces[:number])
		traces = traces[number:]

		queue.lock.Lock()
		queue.dropped += dropped
		queue.lock.Unlock()
	}
}

// sendSome sends all of them in one message, and returns how many traces were lost: ours that Redis did not take, or older
// ones that had to make room.
func (queue *Queue) sendSome(traces [][]byte) (lost int64) {
	ctx, cancel := context.WithTimeout(context.Background(), longestSend)
	defer cancel()
	message := queue.redis.Pipeline()
	var added []*redis.StringCmd
	for _, trace := range traces {
		added = append(added, message.XAdd(ctx, &redis.XAddArgs{Stream: records.TraceStream, Values: []any{records.Field, trace}}))
	}
	shortened := message.XTrimMaxLen(ctx, records.TraceStream, queue.length)
	_, _ = message.Exec(ctx) // each command below knows its own error

	for _, one := range added {
		if one.Err() != nil {
			lost++
		}
	}
	return lost + shortened.Val()
}

// report tells the log how many traces were dropped, if the last time is long enough ago.
func (queue *Queue) report(every time.Duration) {
	now := time.Now()
	if now.Sub(queue.reportedAt) < every {
		return
	}
	queue.lock.Lock()
	dropped := queue.dropped
	queue.dropped = 0
	queue.lock.Unlock()
	if dropped > 0 {
		queue.reportedAt = now
		slog.Error("traces were dropped. Requests are not affected", "traces", dropped)
	}
}
