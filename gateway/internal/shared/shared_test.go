package shared

import (
	"bytes"
	"context"
	"log/slog"
	"net"
	"os"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
)

func TestMain(m *testing.M) {
	slog.SetDefault(slog.New(slog.DiscardHandler))
	os.Exit(m.Run())
}

// gateway is one that listens and sends.
type gateway struct {
	*Redis
	changed chan struct{}
	broken  chan brokenModel // what it heard
}

func startGateway(t *testing.T, address string) *gateway {
	t.Helper()
	redis, err := Connect("redis://" + address)
	if err != nil {
		t.Fatal(err)
	}
	started := &gateway{Redis: redis, changed: make(chan struct{}, 1), broken: make(chan brokenModel, 10)}
	hear := func(model string, wait time.Duration) {
		started.broken <- brokenModel{Model: model, Milliseconds: wait.Milliseconds()}
	}
	ctx, stop := context.WithCancel(t.Context())
	var running sync.WaitGroup
	running.Go(func() { redis.Listen(ctx, started.changed, hear) })
	running.Go(func() { redis.Send(ctx) })
	t.Cleanup(func() {
		stop()
		running.Wait() // both end when ctx ends, or the test hangs
		_ = redis.Close()
	})
	return started
}

// waitForListeners waits until so many gateways listen on a channel.
func waitForListeners(t *testing.T, server *miniredis.Miniredis, channel string, number int) {
	t.Helper()
	for range 500 {
		if server.PubSubNumSub(channel)[channel] == number {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("the gateways do not listen")
}

func receive[Item any](t *testing.T, from <-chan Item) Item {
	t.Helper()
	select {
	case item := <-from:
		return item
	case <-time.After(5 * time.Second):
		t.Fatal("nothing arrives")
		panic("not reached")
	}
}

func TestABrokenModelIsToldToTheOthersOnly(t *testing.T) {
	server := miniredis.RunT(t)
	first, second := startGateway(t, server.Addr()), startGateway(t, server.Addr())
	waitForListeners(t, server, modelBroken, 2)

	first.TellBroken("groq/a", 30*time.Second)
	if heard := receive(t, second.broken); heard.Model != "groq/a" || heard.Milliseconds != 30_000 {
		t.Errorf("heard %+v", heard)
	}
	// The answer comes back over the same way, so the first one would have heard its own message by then.
	second.TellBroken("groq/b", time.Second)
	if heard := receive(t, first.broken); heard.Model != "groq/b" {
		t.Errorf("heard its own message: %+v", heard)
	}
}

func TestStrangeMessagesAreIgnored(t *testing.T) {
	server := miniredis.RunT(t)
	gateway := startGateway(t, server.Addr())
	waitForListeners(t, server, modelBroken, 1)
	for _, text := range []string{
		"", "{", `{"from":"x","model":"a","milliseconds":0}`, `{"from":"x","model":"a","milliseconds":-5}`,
		`{"from":"x","model":"a","milliseconds":9223372036854775807}`, `{"from":"x","model":"a","milliseconds":9223372036854}`,
		`{"from":"x","model":"good","milliseconds":1}`, // the first one that counts
	} {
		server.Publish(modelBroken, text)
	}
	if heard := receive(t, gateway.broken); heard.Model != "good" || heard.Milliseconds != 1 {
		t.Errorf("heard %+v", heard)
	}
}

func TestChangedSettingsAreSignalled(t *testing.T) {
	server := miniredis.RunT(t)
	gateway := startGateway(t, server.Addr())
	waitForListeners(t, server, settingsChanged, 1)

	// Nobody takes the first sign away. The next ones must not block what comes after them.
	for range 3 {
		server.Publish(settingsChanged, "a version")
	}
	server.Publish(modelBroken, `{"from":"x","model":"a","milliseconds":1}`)
	receive(t, gateway.broken)
	receive(t, gateway.changed)
	select {
	case <-gateway.changed:
		t.Error("there was more than one sign")
	default:
	}
}

func TestTheCopyOfTheSettings(t *testing.T) {
	server := miniredis.RunT(t)
	gateway := startGateway(t, server.Addr())
	if _, err := gateway.ReadSettingsCopy(t.Context()); err == nil {
		t.Error("a missing copy is no error")
	}
	if err := server.Set(settingsCopy, "sealed\x00bytes"); err != nil {
		t.Fatal(err)
	}
	if copied, err := gateway.ReadSettingsCopy(t.Context()); err != nil || string(copied) != "sealed\x00bytes" {
		t.Errorf("got %q and %v", copied, err)
	}
}

func TestItWorksAgainAfterRedisWasDown(t *testing.T) {
	server := miniredis.RunT(t)
	first, second := startGateway(t, server.Addr()), startGateway(t, server.Addr())
	waitForListeners(t, server, modelBroken, 2)
	server.Close()
	first.TellBroken("lost", time.Second)

	if err := server.Restart(); err != nil {
		t.Fatal(err)
	}
	waitForListeners(t, server, modelBroken, 2)
	first.TellBroken("arrives", time.Second)
	for receive(t, second.broken).Model != "arrives" { // "lost" may arrive too, if Redis came back quickly
	}
}

func TestTellingNeverWaits(t *testing.T) {
	redis, err := Connect("redis://127.0.0.1:1") // nobody is there, and nobody sends
	if err != nil {
		t.Fatal(err)
	}
	defer redis.Close()
	for range waitingMessages + 10 {
		redis.TellBroken("a", time.Second) // would hang for ever
	}
	if len(redis.broken) != waitingMessages {
		t.Errorf("%d messages wait", len(redis.broken))
	}
}

func TestAWrongAddress(t *testing.T) {
	if _, err := Connect("somewhere"); err == nil {
		t.Error("it was accepted")
	}
}

// A server that takes the connection and then says nothing is worse than one that is away.
func TestHowManyConnections(t *testing.T) {
	for address, expected := range map[string]int{"redis://127.0.0.1:1": mostConnections, "redis://127.0.0.1:1?pool_size=20": 20} {
		redis, err := Connect(address)
		if err != nil {
			t.Fatal(err)
		}
		if got := redis.client.Options().PoolSize; got != expected {
			t.Errorf("%s: %d connections, expected %d", address, got, expected)
		}
		_ = redis.Close()
	}
}

func TestTheCallersTimeLimitCounts(t *testing.T) {
	silent, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer silent.Close()
	redis, err := Connect("redis://" + silent.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer redis.Close()
	if options := redis.client.Options(); options.ReadTimeout != 2*time.Second || options.DialTimeout != 2*time.Second {
		t.Errorf("without a limit of the caller it waits %s", options.ReadTimeout)
	}

	ctx, stop := context.WithTimeout(t.Context(), 100*time.Millisecond)
	defer stop()
	begin := time.Now()
	if _, err := redis.ReadSettingsCopy(ctx); err == nil || time.Since(begin) > time.Second {
		t.Errorf("got %v after %s", err, time.Since(begin))
	}
}

func TestALostMessageIsLogged(t *testing.T) {
	before := slog.Default()
	defer slog.SetDefault(before)
	server := miniredis.RunT(t)
	address := "redis://" + server.Addr()
	send := func() string {
		log := &bytes.Buffer{}
		slog.SetDefault(slog.New(slog.NewJSONHandler(log, nil)))
		redis, err := Connect(address)
		if err != nil {
			t.Fatal(err)
		}
		defer redis.Close()
		redis.TellBroken("groq/a", time.Second)
		ctx, stop := context.WithCancel(t.Context())
		var running sync.WaitGroup
		running.Go(func() { redis.Send(ctx) })
		for len(redis.broken) > 0 {
			time.Sleep(time.Millisecond)
		}
		time.Sleep(300 * time.Millisecond) // enough for this computer to answer or to refuse
		stop()
		running.Wait()
		return log.String()
	}
	if log := send(); log != "" {
		t.Errorf("Redis is there, and the log says %s", log)
	}
	server.Close()
	if log := send(); !strings.Contains(log, "groq/a") {
		t.Errorf("Redis is away, and the log says %q", log)
	}
}
