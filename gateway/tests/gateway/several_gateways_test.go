package gateway_test

import (
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/sealed"
)

// soon is much shorter than the ten seconds after which a gateway asks by itself.
const soon = 3 * time.Second

func (platform *platform) status(key string) int {
	platform.t.Helper()
	response, err := platform.ask(platform.t.Context(), key, "auto", false)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	return response.StatusCode
}

// eventually waits until it is true, and fails if that is not soon.
func eventually(t *testing.T, what string, isTrue func() bool) {
	t.Helper()
	for begin := time.Now(); time.Since(begin) < soon; time.Sleep(20 * time.Millisecond) {
		if isTrue() {
			return
		}
	}
	t.Fatalf("not within %s: %s", soon, what)
}

// waitForListeners waits until so many gateways hear what is said in Redis.
func (platform *platform) waitForListeners(number int) {
	platform.t.Helper()
	const channel = "tomato:settings:changed"
	eventually(platform.t, "all gateways listen", func() bool { return platform.redis.PubSubNumSub(channel)[channel] == number })
}

func TestARevokedKeyStopsWorkingSoonOnEveryGateway(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	first := platform.gateway
	second := platform.startGateway()
	platform.waitUntilReady()
	platform.waitForListeners(2)

	platform.change(func(document *config.Document) { document.Keys = nil })
	platform.redis.Publish("tomato:settings:changed", "a version")
	for _, gateway := range []*gateway{first, second} {
		platform.gateway = gateway
		eventually(t, "the key is refused", func() bool { return platform.status(newKey("first")) == http.StatusUnauthorized })
	}
}

// putCopyIntoRedis does what the control plane does after each change.
func (platform *platform) putCopyIntoRedis() {
	platform.t.Helper()
	box, err := sealed.NewBox(encryptionKey)
	if err != nil {
		platform.t.Fatal(err)
	}
	text, err := json.Marshal(platform.document)
	if err != nil {
		platform.t.Fatal(err)
	}
	if err := platform.redis.Set("tomato:settings", string(box.Seal(text))); err != nil {
		platform.t.Fatal(err)
	}
}

func TestAGatewayStartsWithoutTheControlPlane(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok")
	platform.controlPlaneIsDown(true)
	platform.startGateway()
	time.Sleep(500 * time.Millisecond)
	if platform.ready() == http.StatusOK {
		t.Fatal("it says ready without any settings")
	}

	platform.putCopyIntoRedis()
	platform.waitUntilReady()
	if got := platform.status(newKey("first")); got != http.StatusOK {
		t.Errorf("with the copy in Redis: %d", got)
	}
}

func TestAGatewayStartsWithNothingButItsDisk(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok") // saves its copy
	platform.stopGateway()
	<-platform.stopped
	platform.controlPlaneIsDown(true)
	platform.redis.Close()

	platform.startGateway()
	platform.waitUntilReady()
	if got := platform.status(newKey("first")); got != http.StatusOK {
		t.Errorf("with the copy on disk: %d", got)
	}
}

func TestOneGatewayWarnsTheOthersOfABrokenModel(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-error-500", "b/mock-ok")
	first := platform.gateway
	second := platform.startGateway()
	platform.waitUntilReady()
	platform.waitForListeners(2)

	// Only the second model answers. One call for one question means that the broken model was not even asked.
	callsForOneQuestion := func() int64 {
		before := platform.mockCalls.Load()
		if got := platform.status(newKey("first")); got != http.StatusOK {
			t.Fatalf("got %d", got)
		}
		return platform.mockCalls.Load() - before
	}
	platform.gateway = first
	questions := 0
	for callsForOneQuestion() > 1 {
		questions++
	}
	platform.gateway = second
	eventually(t, "the second gateway does not ask it", func() bool { return callsForOneQuestion() == 1 })
	if questions > 5 || platform.mockCalls.Load() > 12 {
		t.Errorf("the second gateway had to find out by itself: %d questions, %d calls", questions, platform.mockCalls.Load())
	}
}

func TestAWrongEncryptionKeyStopsTheStart(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok")
	platform.settings.EncryptionKeys = "short"
	platform.startGateway()
	select {
	case err := <-platform.stopped:
		if err == nil {
			t.Error("it stopped without a reason")
		}
	case <-time.After(soon):
		t.Error("it runs")
	}
}
