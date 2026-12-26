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
	firstRequests = 2000 // they also fill what stays full, such as connections
	moreRequests  = 8000
	atOnce        = 200
	looks         = 10

	// mostGrowth is 25 bytes for each of the later requests. Without a leak it was never more than 103 KB, also on a busy
	// computer: one connection to Redis more or less has buffers of 64 KB.
	// Do not run this test with -cpuprofile: the profile itself grows in the same memory, by 300 KB.
	mostGrowth = 200 << 10

	// moreGoroutines: a few of Go's own come and go.
	moreGoroutines = 3

	// patience is how often we measure before we send more. That takes half a minute.
	patience = 15

	// rounds: a leak grows in each of them. Connections and buffers grow too, and then stop. With the race detector, that is
	// up to 500 KB, after 8,000 requests as well as after 32,000.
	rounds = 3
)

// A gateway runs for months. Whatever a request leaves behind, in memory or as a goroutine (a task that Go runs beside
// others), would one day fill it. So after thousands of good and bad requests the gateway must be as small as before.
func TestRequestsLeaveNothingBehind(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok", "b/mock-breaks-midway")
	// Each connection to Redis has buffers of 64 KB, and those for many commands at once 256 KB. With a number that comes
	// and goes, they would hide a leak.
	platform.settings.Redis += "?pool_size=4&min_idle_conns=4&pipeline_read_buffer_size=1024&pipeline_write_buffer_size=1024"
	platform.startGateway()
	platform.waitUntilReady()
	t.Cleanup(func() { platform.redis.Close() }) // whichever it is then. Closing each one here would keep them all in memory

	platform.sendMixture(t, firstRequests)
	memoryBefore, tasksBefore := platform.measure(t)
	for range 2 { // the smallest of three. Something that is still finishing here would hide a leak
		memory, tasks := platform.measure(t)
		memoryBefore, tasksBefore = min(memoryBefore, memory), min(tasksBefore, tasks)
	}

	for round := 1; round <= rounds; round++ {
		// On a busy computer Redis is late, and usage waits in the gateway until it has been handed in, sometimes for half a
		// minute. That looks like a leak and goes away. A leak stays.
		platform.sendMixture(t, moreRequests)
		memory, tasks := platform.measure(t)
		for look := 1; look < patience && (memory > memoryBefore+mostGrowth || tasks > tasksBefore+moreGoroutines); look++ {
			memory, tasks = platform.measure(t)
		}
		t.Logf("round %d: %d KB became %d KB, %d goroutines became %d", round, memoryBefore>>10, memory>>10, tasksBefore, tasks)
		if memory <= memoryBefore+mostGrowth && tasks <= tasksBefore+moreGoroutines {
			return
		}
		memoryBefore, tasksBefore = memory, tasks
	}
	t.Errorf("it grew in each of %d rounds", rounds)
}

// sendMixture sends requests of five kinds. Each ends in another way, because leaks hide in the ways that are rare.
func (platform *platform) sendMixture(t *testing.T, requests int) {
	t.Helper()
	places := make(chan struct{}, atOnce)
	var all sync.WaitGroup
	for number := range requests {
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

	// Something may still be finishing. So look several times within two seconds: the smallest number is what really stays.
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
