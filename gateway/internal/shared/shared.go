// Package shared is what gateways hear through Redis: that settings have changed, and that a model is broken.
//
// All of it only makes things quicker. Without Redis a gateway asks for new settings every ten seconds, and finds out by
// itself that a model is broken.
package shared

import (
	"context"
	"encoding/json/v2"
	"fmt"
	"log/slog"
	"math"
	"time"
	"uuid"

	"github.com/redis/go-redis/v9"
)

// The names in Redis. The control plane uses the first two as well, in repositories/settings_in_redis.py.
const (
	settingsCopy    = "tomato:settings"
	settingsChanged = "tomato:settings:changed"
	modelBroken     = "tomato:model:broken"
)

const (
	longestWait = 2 * time.Second // Redis is near and quick. If it does not answer by then, it will not

	// mostConnections is for one gateway. The library would take 10 for each core. With 2 cores, 500 streams had to queue for
	// them: half of the callers waited 56 ms longer, although Redis had little to do. 50 were enough in the load test.
	mostConnections = 100

	// waitingMessages is how many messages may wait to be sent. More are dropped, because no request may wait for them.
	waitingMessages = 64
)

// Redis is our connection to it.
type Redis struct {
	client *redis.Client
	us     string // tells our own messages apart
	broken chan brokenModel
}

// brokenModel is a message. The duration and not the time of its end, because the clocks of two computers differ.
type brokenModel struct {
	From         string `json:"from"` // which gateway says it
	Model        string `json:"model"`
	Milliseconds int64  `json:"milliseconds"` // how long nobody should ask the model
}

// Connect reads an address such as redis://127.0.0.1:6380/0. It does not wait for the connection.
func Connect(address string) (*Redis, error) {
	options, err := redis.ParseURL(address)
	if err != nil {
		return nil, err
	}
	options.DialTimeout, options.ReadTimeout, options.WriteTimeout = longestWait, longestWait, longestWait
	options.ContextTimeoutEnabled = true // otherwise the library ignores the time limit of whoever asks
	if options.PoolSize == 0 {           // the address may name a number: redis://…?pool_size=20
		options.PoolSize = mostConnections
	}
	return &Redis{client: redis.NewClient(options), us: uuid.NewV7().String(), broken: make(chan brokenModel, waitingMessages)}, nil
}

// libraryLog brings what the library says into our own log. It repeats itself while Redis is away, so it is only for
// whoever looks for the details.
type libraryLog struct{}

// init runs once, before everything else in the program. The library has one log for all connections.
func init() {
	redis.SetLogger(libraryLog{})
}

// Printf is part of the library's interface for a log.
func (libraryLog) Printf(ctx context.Context, format string, values ...any) {
	slog.DebugContext(ctx, "redis: "+fmt.Sprintf(format, values...))
}

// ReadSettingsCopy returns the sealed copy that the control plane keeps.
func (shared *Redis) ReadSettingsCopy(ctx context.Context) ([]byte, error) {
	return shared.client.Get(ctx, settingsCopy).Bytes()
}

// TellBroken tells the other gateways that a model is broken. It never waits.
func (shared *Redis) TellBroken(model string, wait time.Duration) {
	select {
	case shared.broken <- brokenModel{From: shared.us, Model: model, Milliseconds: wait.Milliseconds()}:
	default: // the line is full, probably because Redis is down
	}
}

// Send sends what TellBroken collects, until ctx ends.
func (shared *Redis) Send(ctx context.Context) {
	for {
		select {
		case message := <-shared.broken:
			text, err := json.Marshal(message)
			if err == nil {
				err = shared.client.Publish(ctx, modelBroken, text).Err()
			}
			if err != nil {
				slog.Warn("the other gateways do not know that a model is broken", "model", message.Model, "error", err)
			}
		case <-ctx.Done():
			return
		}
	}
}

// Listen receives messages until ctx ends. The library connects again by itself when the connection breaks; what was
// sent in between is lost.
func (shared *Redis) Listen(ctx context.Context, changed chan<- struct{}, isBroken func(model string, wait time.Duration)) {
	subscription := shared.client.Subscribe(ctx, settingsChanged, modelBroken)
	defer subscription.Close()
	messages := subscription.Channel()
	for {
		select {
		case message, isOpen := <-messages:
			if !isOpen {
				return
			}
			if message.Channel == settingsChanged {
				signal(changed)
				continue
			}
			shared.hearBroken(message.Payload, isBroken)
		case <-ctx.Done():
			return
		}
	}
}

// signal leaves one sign. If one is there already, it is enough: whoever finds it looks for everything new.
func signal(changed chan<- struct{}) {
	select {
	case changed <- struct{}{}:
	default:
	}
}

func (shared *Redis) hearBroken(text string, isBroken func(model string, wait time.Duration)) {
	var message brokenModel
	if err := json.Unmarshal([]byte(text), &message); err != nil {
		slog.Warn("a message from another gateway is not readable", "error", err)
		return
	}
	isPossible := message.Milliseconds > 0 && message.Milliseconds < math.MaxInt64/int64(time.Millisecond)
	if message.From != shared.us && isPossible {
		isBroken(message.Model, time.Duration(message.Milliseconds)*time.Millisecond)
	}
}

// Client is the connection itself, for the limits.
func (shared *Redis) Client() *redis.Client {
	return shared.client
}

// Close ends the connection.
func (shared *Redis) Close() error {
	return shared.client.Close()
}
