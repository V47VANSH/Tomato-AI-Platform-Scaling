// Package gateway_test runs a whole gateway against a pretend control plane and the mock provider, over real connections.
//
// The rules have unit tests beside the code. Here is what only shows when everything runs: words that arrive one by one,
// callers who leave, a new key that works at once, and stopping without losing an answer.
package gateway_test

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/mockprovider"
	"tomato-ai-platform/gateway/internal/startup"
)

const (
	token      = "the gateway's own token"
	firstWord  = 100 * time.Millisecond
	wordPause  = 30 * time.Millisecond
	mockAnswer = "This is a fixed answer from the mock provider."
)

func TestMain(m *testing.M) {
	slog.SetDefault(slog.New(slog.DiscardHandler))
	os.Exit(m.Run())
}

// newKey makes a key with the form of a real one from a short name.
func newKey(name string) string {
	return "tmt_" + name + strings.Repeat("0", 43-len(name))
}

// An invented key: 32 times the letter k.
var encryptionKey = base64.StdEncoding.EncodeToString([]byte(strings.Repeat("k", 32)))

// platform is everything around the gateways, and the gateway that is asked at the moment.
type platform struct {
	*gateway
	t         *testing.T
	mock      *httptest.Server
	redis     *miniredis.Miniredis
	settings  startup.Settings // of all gateways, without an address
	mockCalls atomic.Int64     // how often the mock provider was asked

	lock     sync.Mutex
	document config.Document
	isDown   bool
}

type gateway struct {
	address     string
	stopGateway context.CancelFunc
	stopped     chan error
}

// startPlatform starts one gateway whose team has the key "first". Its route asks the models in this order. A model is
// written as "provider/name of a mock model".
func startPlatform(t *testing.T, limits api.Limits, models ...string) *platform {
	t.Helper()
	platform := newPlatform(t, limits, models...)
	platform.startGateway()
	platform.waitUntilReady()
	return platform
}

// fillCounters does what the ingester does with a new Redis.
func fillCounters(server *miniredis.Miniredis) {
	_ = server.Set(limits.Ready, "1")
}

func newPlatform(t *testing.T, limits api.Limits, models ...string) *platform {
	t.Helper()
	platform := &platform{t: t, redis: miniredis.RunT(t)}
	fillCounters(platform.redis)
	mock := mockprovider.NewServer(mockprovider.Settings{FirstWordDelay: firstWord, WordDelay: wordPause})
	platform.mock = httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		platform.mockCalls.Add(1)
		mock.ServeHTTP(response, request)
	}))
	t.Cleanup(platform.mock.Close)
	platform.document = platform.describe(models)
	controlPlane := httptest.NewServer(http.HandlerFunc(platform.answerAsControlPlane))
	t.Cleanup(controlPlane.Close)

	platform.settings = startup.Settings{
		ControlPlane: controlPlane.URL, Token: token,
		Redis: "redis://" + platform.redis.Addr(), TraceRedis: "redis://" + platform.redis.Addr() + "/1", TracesWaiting: 1000, EncryptionKeys: encryptionKey, StateFolder: t.TempDir(), Ingester: "http://127.0.0.1:1", JournalToken: "a token",
		Limits: limits, RequestsPerModel: limits.Requests, PauseBeforeStopping: 300 * time.Millisecond,
		HasTestHooks: true, TestRoute: "default", Gateways: 2, TestAllowance: 1_000_000_000,
	}
	return platform
}

// startGateway starts one more gateway. From now on it is the one that is asked.
func (platform *platform) startGateway() *gateway {
	platform.t.Helper()
	settings := platform.settings
	settings.Address = findFreeAddress(platform.t)
	ctx, stop := context.WithCancel(context.Background())
	started := &gateway{address: settings.Address, stopGateway: stop, stopped: make(chan error, 1)}
	finished := make(chan struct{})
	go func() {
		started.stopped <- startup.Run(ctx, settings, os.Getenv)
		close(finished)
	}()
	platform.t.Cleanup(func() {
		stop()
		http.DefaultClient.CloseIdleConnections()
		<-finished // its files are closed now, so that the test can delete its folder
	})
	platform.gateway = started
	return started
}

var manyPlaces = api.Limits{Requests: 1000, RequestsPerTeam: 1000, BodyBytes: 1 << 30}

func (platform *platform) describe(models []string) config.Document {
	document := config.Document{Format: 1, Version: "1", Access: []config.AccessDocument{{ID: 1}}} // nothing beyond what everyone has
	route := config.RouteDocument{ID: "route", Name: "default", Strategy: "cheapest"}
	seen := map[string]bool{}
	for position, name := range models {
		provider, upstream, _ := strings.Cut(name, "/")
		if !seen[provider] {
			seen[provider] = true
			document.Providers = append(document.Providers, config.ProviderDocument{Name: provider, DataLevel: "internal", BaseURL: platform.mock.URL + "/v1"})
		}
		document.Models = append(document.Models, config.ModelDocument{
			ID: "model " + name, Name: name, Kind: "chat", Provider: provider, UpstreamName: upstream, SupportsTools: true, ContextWindow: 10_000, InputPrice: int64(position),
		})
		document.Everyone = append(document.Everyone, config.NameDocument{Kind: "model", ID: "model " + name, Name: name})
		route.Targets = append(route.Targets, config.TargetDocument{Model: name, Weight: 1})
	}
	document.Everyone = append(document.Everyone, config.NameDocument{Kind: "route", ID: route.ID, Name: route.Name})
	document.Routes = []config.RouteDocument{route}
	document.Roles = []config.RoleDocument{{ID: "role"}}
	document.Teams = []config.TeamDocument{{ID: "team", DefaultRouteID: "route", PIIMode: "redact", KeepsTexts: true}}
	document.Keys = []config.KeyDocument{describeKey(newKey("first"))}
	return document
}

func describeKey(key string) config.KeyDocument {
	digest := sha256.Sum256([]byte(key))
	return config.KeyDocument{ID: key[4:9], Hash: hex.EncodeToString(digest[:]), TeamID: "team", RoleID: "role", OwnerKind: "application", Uses: []string{"models"}, Access: 1, KeepsTexts: true}
}

func (platform *platform) answerAsControlPlane(response http.ResponseWriter, request *http.Request) {
	platform.lock.Lock()
	defer platform.lock.Unlock()
	switch {
	case !platform.isDown && request.URL.Path == "/internal/eval/team":
		key := newKey(fmt.Sprintf("test%d", len(platform.document.Keys)))
		platform.document.Keys = append(platform.document.Keys, describeKey(key))
		platform.document.Version += "."
		_ = json.NewEncoder(response).Encode(map[string]string{"api_key": key})
	case platform.isDown:
		response.WriteHeader(http.StatusInternalServerError)
	case request.Header.Get("Authorization") != "Bearer "+token:
		response.WriteHeader(http.StatusUnauthorized)
	case request.Header.Get("If-None-Match") == `"`+platform.document.Version+`"`:
		response.WriteHeader(http.StatusNotModified)
	default:
		_ = json.NewEncoder(response).Encode(platform.document)
	}
}

// change changes the settings, as the console does.
func (platform *platform) change(change func(*config.Document)) {
	platform.lock.Lock()
	defer platform.lock.Unlock()
	change(&platform.document)
	platform.document.Version += "."
}

func (platform *platform) controlPlaneIsDown(isDown bool) {
	platform.lock.Lock()
	defer platform.lock.Unlock()
	platform.isDown = isDown
}

func findFreeAddress(t *testing.T) string {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0") // port 0: the system chooses one
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	return listener.Addr().String()
}

// stopAndSettle stops the gateway. A bill is written after its answer, and once a gateway has stopped all of them are there.
func (platform *platform) stopAndSettle() {
	platform.t.Helper()
	platform.gateway.stopGateway()
	if err := <-platform.gateway.stopped; err != nil {
		platform.t.Fatal(err)
	}
}

func (platform *platform) waitUntilReady() {
	platform.t.Helper()
	for range 200 {
		if platform.ready() == http.StatusOK {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	platform.t.Fatal("the gateway does not become ready")
}

func (platform *platform) ready() int {
	response, err := http.Get("http://" + platform.address + "/ready")
	if err != nil {
		return 0
	}
	response.Body.Close()
	return response.StatusCode
}

// ask sends a question. The caller closes the body.
func (platform *platform) ask(ctx context.Context, key, model string, stream bool, headers ...string) (*http.Response, error) {
	body := fmt.Sprintf(`{"model": %q, "stream": %t, "messages": [{"role": "user", "content": "Where is my order?"}]}`, model, stream)
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://"+platform.address+"/v1/chat/completions", strings.NewReader(body))
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+key)
	for position := 0; position < len(headers); position += 2 {
		request.Header.Set(headers[position], headers[position+1])
	}
	return http.DefaultClient.Do(request)
}

// streamed is what a caller saw of a streamed answer.
type streamed struct {
	text     string
	arrivals []time.Duration // of each word
	isWhole  bool            // [DONE] came
	hasError bool
}

func readStream(response *http.Response, begin time.Time) streamed {
	defer response.Body.Close()
	var seen streamed
	lines := bufio.NewScanner(response.Body)
	for lines.Scan() {
		data, isData := strings.CutPrefix(lines.Text(), "data: ")
		if !isData {
			continue
		}
		if data == "[DONE]" {
			seen.isWhole = true
			continue
		}
		var piece struct {
			Error   *struct{} `json:"error"`
			Choices []struct {
				Delta struct {
					Content string `json:"content"`
				} `json:"delta"`
			} `json:"choices"`
		}
		_ = json.Unmarshal([]byte(data), &piece) // what cannot be read has no words, and the test sees that
		seen.hasError = seen.hasError || piece.Error != nil
		for _, choice := range piece.Choices {
			if choice.Delta.Content != "" {
				seen.text += choice.Delta.Content
				seen.arrivals = append(seen.arrivals, time.Since(begin))
			}
		}
	}
	return seen
}
