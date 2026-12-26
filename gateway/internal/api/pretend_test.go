package api

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

const goodKey = "tmt_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"

const question = `{"model": "auto", "messages": [{"role": "user", "content": "My number is 98765 43210"}]}`

// pretendProvider says "It" and "works", unless the test gives it something else to do.
type pretendProvider struct {
	name  string
	first func(ctx context.Context) error // runs before the first word
	last  error                           // comes after the words, in place of the end
}

func (provider *pretendProvider) Name() string { return provider.name }

func (provider *pretendProvider) Stream(ctx context.Context, _ chat.Request) (providers.Stream, error) {
	if provider.first != nil {
		if err := provider.first(ctx); err != nil {
			return nil, err
		}
	}
	return &pretendStream{last: provider.last, chunks: []chat.Chunk{
		sayWord("It"), sayWord("works"), {ID: "1", Object: "chat.completion.chunk", Created: 5, Choices: []chat.ChunkChoice{}, Usage: &chat.Usage{PromptTokens: 9, CompletionTokens: 2, TotalTokens: 11}},
	}}, nil
}

func sayWord(word string) chat.Chunk {
	return chat.Chunk{ID: "1", Object: "chat.completion.chunk", Created: 5, Choices: []chat.ChunkChoice{{Delta: chat.Delta{Content: &word}}}}
}

type pretendStream struct {
	chunks []chat.Chunk
	last   error
}

func (stream *pretendStream) Next() (chat.Chunk, error) {
	if len(stream.chunks) == 1 && stream.last != nil {
		return chat.Chunk{}, stream.last
	}
	if len(stream.chunks) == 0 {
		return chat.Chunk{}, io.EOF
	}
	chunk := stream.chunks[0]
	stream.chunks = stream.chunks[1:]
	return chunk, nil
}

func (stream *pretendStream) Close() {}

// world is a gateway with two providers, "one" and "two", and one team.
type world struct {
	t        *testing.T
	one, two *pretendProvider
	store    *config.Store
	server   *Server
	limiter  pipeline.Limiter
	traces   pretendTraces

	team      config.TeamDocument // only its limits and guardrails
	groups    []config.GuardrailGroupDocument
	policies  []config.PolicyDocument
	perMinute *int                   // of the only key
	shadow    *config.ShadowDocument // of the team's own route "ours", which goes to model-one
}

func (world *world) FetchSettings(context.Context, string) (*config.Document, error) {
	digest, team := sha256.Sum256([]byte(goodKey)), "the-team"
	return &config.Document{
		Format: 1, Version: "1",
		Providers: []config.ProviderDocument{{Name: "one", DataLevel: "internal"}, {Name: "two", DataLevel: "internal"}},
		Models: []config.ModelDocument{
			{ID: "1", Name: "model-one", Kind: "chat", Provider: "one", ContextWindow: 1000, InputPrice: 1},
			{ID: "2", Name: "model-two", Kind: "chat", Provider: "two", ContextWindow: 1000, InputPrice: 2},
		},
		Routes: []config.RouteDocument{
			{ID: "route", Name: "default", Strategy: "cheapest", Targets: []config.TargetDocument{{Model: "model-one"}, {Model: "model-two"}}},
			{ID: "ours", TeamID: &team, Name: "ours", Strategy: "cheapest", Targets: []config.TargetDocument{{Model: "model-one"}}, Shadow: world.shadow},
			{ID: "by weight", Name: "shared-by-weight", Strategy: "weighted", Targets: []config.TargetDocument{{Model: "model-one", Weight: 1}, {Model: "model-two", Weight: 1}}},
		},
		Roles:   []config.RoleDocument{{ID: "role", Permissions: []string{"development_keys.create"}}},
		Teams:   []config.TeamDocument{{ID: "the-team", DefaultRouteID: "route", PIIMode: "redact", Budgets: world.team.Budgets, BlockedTopics: world.team.BlockedTopics}},
		Keys:    []config.KeyDocument{{ID: "the-key", Hash: hex.EncodeToString(digest[:]), TeamID: "the-team", RoleID: "role", Uses: []string{"models"}, RPMLimit: world.perMinute, Access: 1}},
		Members: []config.MemberDocument{{TeamID: "the-team", PersonID: "asha", RoleID: "role", Access: 1}},
		Everyone: []config.NameDocument{
			{Kind: "model", ID: "1", Name: "model-one"}, {Kind: "model", ID: "2", Name: "model-two"},
			{Kind: "route", ID: "route", Name: "default"}, {Kind: "route", ID: "by weight", Name: "shared-by-weight"},
			{Kind: "route", ID: "ours", Name: "ours"},
		},
		Access:          []config.AccessDocument{{ID: 1}},
		GuardrailGroups: world.groups, Policies: world.policies,
		PassKeys: []config.PassKeyDocument{{ID: "signer", PublicKey: signer.Public().(ed25519.PublicKey)}},
	}, nil
}

var signer = ed25519.NewKeyFromSeed([]byte(strings.Repeat("p", ed25519.SeedSize)))

// passOfAsha makes what the control plane gives to somebody who opens the playground.
func passOfAsha() string {
	return signPass(`{"sub":"asha","team":"the-team","exp":4102444800}`)
}

// passForAnEvaluation makes what our eval runner gets, for a comparison that Asha has started.
func passForAnEvaluation() string {
	return signPass(`{"sub":"asha","team":"the-team","for":"evaluation","exp":4102444800}`)
}

func signPass(claims string) string {
	encode := base64.RawURLEncoding.EncodeToString
	content := encode([]byte(`{"alg":"EdDSA","typ":"tomato-pass+jwt","kid":"signer"}`)) + "." + encode([]byte(claims))
	return content + "." + encode(ed25519.Sign(signer, []byte(content)))
}

func newWorld(t *testing.T) *world {
	t.Helper()
	world := &world{t: t, one: &pretendProvider{name: "one"}, two: &pretendProvider{name: "two"}, limiter: admitAll{}}
	connect := func(provider config.ProviderDocument, _ config.Secrets) providers.Provider {
		if provider.Name == "one" {
			return world.one
		}
		return world.two
	}
	world.store = config.NewStore(world, func(document config.Document) (*config.Settings, error) {
		return config.Prepare(document, config.Credentials{}, connect)
	})
	world.restart(Limits{Requests: 10, RequestsPerTeam: 10, BodyBytes: 1 << 20})
	return world
}

// admitAll is a limiter without limits. Tests with pretended time cannot use a network, and so no Redis.
type admitAll struct{}

func (admitAll) Admit(context.Context, limits.Ask) (*limits.Admission, *limits.Refusal, error) {
	return &limits.Admission{}, nil, nil
}

func (admitAll) Settle(context.Context, *limits.Admission, limits.Amount, []byte) error { return nil }

// useRealLimits counts in a small Redis inside this test.
func (world *world) useRealLimits() {
	server := miniredis.RunT(world.t)
	_ = server.Set(limits.Ready, "1")
	client := redis.NewClient(&redis.Options{Addr: server.Addr(), ContextTimeoutEnabled: true})
	world.t.Cleanup(func() { _ = client.Close() })
	world.limiter = limits.New(client, 0)
	world.restart(Limits{Requests: 10, RequestsPerTeam: 10, BodyBytes: 1 << 20})
}

// pretendTraces keeps all traces.
type pretendTraces struct {
	lock sync.Mutex
	all  []records.Trace
}

func (traces *pretendTraces) Add(trace records.Trace) {
	traces.lock.Lock()
	defer traces.lock.Unlock()
	traces.all = append(traces.all, trace)
}

// take returns the traces since the last time.
func (traces *pretendTraces) take() []records.Trace {
	traces.lock.Lock()
	defer traces.lock.Unlock()
	taken := traces.all
	traces.all = nil
	return taken
}

type pretendBook struct{}

func (pretendBook) Add(journal.Entry) {}

func (world *world) restart(places Limits) {
	parts := pipeline.Parts{PlacesPerModel: 10, Limiter: world.limiter, Book: pretendBook{}}
	world.server = NewServer(world.store, pipeline.New(parts), &world.traces, places, false)
}

// send sends one request. headers are names and values in turn.
func (world *world) send(method, address, body string, headers ...string) *httptest.ResponseRecorder {
	request := httptest.NewRequestWithContext(world.t.Context(), method, address, strings.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+goodKey)
	for position := 0; position < len(headers); position += 2 {
		request.Header.Set(headers[position], headers[position+1])
	}
	return world.sendRequest(request)
}

func (world *world) sendRequest(request *http.Request) *httptest.ResponseRecorder {
	response := httptest.NewRecorder()
	world.server.Handler().ServeHTTP(response, request)
	return response
}

func (world *world) ask(body string, headers ...string) *httptest.ResponseRecorder {
	return world.send("POST", "/v1/chat/completions", body, headers...)
}

// holdOne makes the first provider wait. It returns after a request has arrived there, with a function that lets it go on.
func (world *world) holdOne() (letGo func()) {
	arrived, goOn, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	world.one.first = func(context.Context) error {
		close(arrived)
		<-goOn
		return nil
	}
	go func() {
		defer close(done)
		if response := world.ask(question); response.Code != http.StatusOK {
			world.t.Errorf("the one who had a place got %d", response.Code)
		}
	}()
	<-arrived
	world.one.first = nil
	return func() {
		close(goOn)
		<-done
	}
}

func expectError(t *testing.T, response *httptest.ResponseRecorder, status int, code, words string) {
	t.Helper()
	if response.Code != status || !strings.Contains(response.Body.String(), `"code":"`+code+`"`) || !strings.Contains(response.Body.String(), words) {
		t.Errorf("got %d %s, expected %d %s with %q", response.Code, response.Body, status, code, words)
	}
}

// readLog collects the log of a test.
func readLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	before := slog.Default()
	log := &bytes.Buffer{}
	slog.SetDefault(slog.New(slog.NewJSONHandler(log, &slog.HandlerOptions{Level: slog.LevelDebug})))
	t.Cleanup(func() { slog.SetDefault(before) })
	return log
}

var second = time.Second

// TestMain runs before all tests of this folder. It keeps their output readable; tests of the log use readLog.
func TestMain(m *testing.M) {
	slog.SetDefault(slog.New(slog.DiscardHandler))
	m.Run()
}
