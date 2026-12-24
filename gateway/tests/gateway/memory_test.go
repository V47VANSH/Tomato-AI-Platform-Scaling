package gateway_test

import (
	"context"
	"io"
	"net/http"
	"runtime"
	"sync"
	"testing"
	"time"
)

const (
	rounds           = 5
	requestsPerRound = 1000
	atOnce           = 200

	// mostGrowth is for all rounds after the first together, 4,000 requests: less than 40 bytes for each. Without a leak the
	// rounds differed by 30 KB.
	mostGrowth = 150 << 10
)

// A gateway runs for months. Whatever a request leaves behind, in memory or as a goroutine (a task that Go runs beside
// others), would one day fill it. So the same mixture of good and bad requests is sent again and again: after each round
// the gateway must be as small as before.
func TestRequestsLeaveNothingBehind(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok", "b/mock-breaks-midway")

	platform.sendMixture(t)
	memory, tasks := platform.measure(t)
	firstMemory, firstTasks := memory, tasks
	for round := 2; round <= rounds; round++ {
		platform.sendMixture(t)
		memory, tasks = platform.measure(t)
		t.Logf("round %d: %d KB, %d goroutines", round, memory>>10, tasks)
	}

	if growth := memory - firstMemory; growth > mostGrowth {
		t.Errorf("memory grew by %d KB in %d requests", growth>>10, (rounds-1)*requestsPerRound)
	}
	if tasks > firstTasks+5 { // a few of Go's own come and go
		t.Errorf("%d goroutines became %d", firstTasks, tasks)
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

// measure waits until everything is quiet, lets Go tidy up, and counts what is left.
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
	// Up to 512 connections to a provider stay open on purpose. Without this, their number would hide a leak.
	http.DefaultClient.CloseIdleConnections()
	platform.mock.CloseClientConnections()

	time.Sleep(2 * time.Second)
	runtime.GC()
	runtime.GC() // the second run removes what the first one only marked
	var statistics runtime.MemStats
	runtime.ReadMemStats(&statistics)
	return int(statistics.HeapAlloc), runtime.NumGoroutine()
}
