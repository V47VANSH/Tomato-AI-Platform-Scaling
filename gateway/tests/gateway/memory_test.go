package gateway_test

import (
	"context"
	"io"
	"math"
	"net/http"
	"runtime"
	"sync"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
)

const (
	rounds           = 5
	requestsPerRound = 1000
	atOnce           = 200
	looks            = 10

	// mostGrowth is for the 2,000 requests of two rounds: 50 bytes for each. Without a leak it was never more than 46 KB.
	// Do not run this test with -cpuprofile: the profile itself grows in the same memory, by 300 KB.
	mostGrowth = 100 << 10
)

// A gateway runs for months. Whatever a request leaves behind, in memory or as a goroutine (a task that Go runs beside
// others), would one day fill it. So the same mixture of good and bad requests is sent again and again: after each round
// the gateway must be as small as before.
func TestRequestsLeaveNothingBehind(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok", "b/mock-breaks-midway")
	// Each connection to Redis has buffers of 64 KB. With a number that comes and goes, they would hide a leak.
	platform.settings.Redis += "?pool_size=4&min_idle_conns=4"
	platform.startGateway()
	platform.waitUntilReady()
	t.Cleanup(func() { platform.redis.Close() }) // whichever it is then. Closing each one here would keep them all in memory

	var memory, tasks [rounds + 1]int // by the number of the round, from 1
	for round := 1; round <= rounds; round++ {
		platform.sendMixture(t)
		memory[round], tasks[round] = platform.measure(t)
		t.Logf("round %d: %d KB, %d goroutines", round, memory[round]>>10, tasks[round])
	}

	// The first round fills what stays full, such as connections. After that a buffer more or less is no leak: a leak is
	// what makes every later round bigger, also the smaller one of the last two.
	if growth := min(memory[rounds-1], memory[rounds]) - memory[2]; growth > mostGrowth {
		t.Errorf("memory grew by %d KB", growth>>10)
	}
	if left := min(tasks[rounds-1], tasks[rounds]); left > tasks[2]+3 { // a few of Go's own come and go
		t.Errorf("%d goroutines became %d", tasks[2], left)
	}
}

// sendMixture sends one round. Each kind of request ends in another way, because leaks hide in the ways that are rare.
func (platform *platform) sendMixture(t *testing.T) {
	t.Helper()
	places := make(chan struct{}, atOnce)
	var all sync.WaitGroup
	for number := range requestsPerRound {
		places <- struct{}{}
		all.Go(func() {
			defer func() { <-places }()
			switch number % 5 {
			case 0:
				platform.askAndRead(t, "first", "auto", true)
			case 1:
				platform.askAndRead(t, "first", "auto", false)
			case 2:
				platform.askAndLeave(t)
			case 3:
				platform.askAndRead(t, "first", "b/mock-breaks-midway", true)
			case 4:
				platform.askAndRead(t, "unknown", "auto", true)
			}
		})
	}
	all.Wait()
}

func (platform *platform) askAndRead(t *testing.T, key, model string, stream bool) {
	response, err := platform.ask(t.Context(), newKey(key), model, stream)
	if err != nil {
		t.Error(err)
		return
	}
	defer response.Body.Close()
	_, _ = io.Copy(io.Discard, response.Body)
}

// askAndLeave hangs up after the first bytes.
func (platform *platform) askAndLeave(t *testing.T) {
	ctx, hangUp := context.WithCancel(t.Context())
	defer hangUp()
	response, err := platform.ask(ctx, newKey("first"), "auto", true)
	if err != nil {
		t.Error(err)
		return
	}
	defer response.Body.Close()
	_, _ = response.Body.Read(make([]byte, 10))
}

// replaceRedis puts an empty one at the same address. The pretend Redis lives in this process too, and it remembers the
// name of every key it ever had, even after it was emptied. That would look like a leak of the gateway.
func (platform *platform) replaceRedis(t *testing.T) {
	t.Helper()
	address := platform.redis.Addr()
	platform.redis.Close()
	platform.redis = miniredis.NewMiniRedis()
	if err := platform.redis.StartAddr(address); err != nil {
		t.Fatal(err)
	}
	fillCounters(platform.redis)
}

// measure lets everything become quiet and Go tidy up, and counts what is left.
func (platform *platform) measure(t *testing.T) (memory, goroutines int) {
	t.Helper()
	// The mock provider remembers every request on purpose. That is no leak of the gateway.
	forget, err := http.NewRequestWithContext(t.Context(), http.MethodDelete, platform.mock.URL+"/mock/requests", nil)
	if err != nil {
		t.Fatal(err)
	}
	response, err := http.DefaultClient.Do(forget)
	if err != nil {
		t.Fatal(err)
	}
	response.Body.Close()
	if response.StatusCode != http.StatusNoContent {
		t.Fatalf("the mock provider did not forget its requests: %d", response.StatusCode)
	}
	platform.replaceRedis(t)
	// Up to 512 connections to a provider stay open on purpose. Without this, their number would hide a leak.
	http.DefaultClient.CloseIdleConnections()
	platform.mock.CloseClientConnections()

	// On a busy computer something may still be finishing, which looks like 100 KB of leak. So look several times within two
	// seconds: the smallest number is what really stays.
	memory, goroutines = math.MaxInt, math.MaxInt
	for range looks {
		time.Sleep(2 * time.Second / looks)
		runtime.GC()
		runtime.GC() // the second run removes what the first one only marked
		var statistics runtime.MemStats
		runtime.ReadMemStats(&statistics)
		memory, goroutines = min(memory, int(statistics.HeapAlloc)), min(goroutines, runtime.NumGoroutine())
	}
	return memory, goroutines
}
