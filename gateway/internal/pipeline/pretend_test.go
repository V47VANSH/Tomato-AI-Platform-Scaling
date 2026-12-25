package pipeline

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/providers"
)

// What one attempt with a pretend provider does.
type behaviour struct {
	stream    *pretendStream        // in place of all below
	chunks    []chat.Chunk          // the same: exactly these pieces
	fails     providers.FailureKind // before the first word. Empty: it answers
	rest      time.Duration         // the advice in Retry-After
	explains  string
	status    int // of the refusal
	firstWord time.Duration
	breaksOff bool        // after two words
	says      string      // in place of the usual words
	calls     string      // the arguments of a tool call, in place of words
	usage     *chat.Usage // in place of the usual count
}

var answers = behaviour{firstWord: time.Second}

// pretendProviders stand in for all providers. Each model follows its own script: the first behaviour for the first
// attempt, and so on. The last one is repeated.
type pretendProviders struct {
	lock    sync.Mutex
	scripts map[string][]behaviour // by the provider's name for the model
	asked   []string
	got     []chat.Request
	closed  int

	outsider *outsider // does the checks that ask somebody else
}

func (all *pretendProviders) connect(document config.ProviderDocument, _ config.Secrets) providers.Provider {
	if document.Name == "outside" {
		return all.outsider
	}
	return &pretendProvider{name: document.Name, all: all}
}

type pretendProvider struct {
	name string
	all  *pretendProviders
}

func (provider *pretendProvider) Name() string { return provider.name }

func (provider *pretendProvider) Stream(ctx context.Context, request chat.Request) (providers.Stream, error) {
	all := provider.all
	all.lock.Lock()
	all.asked = append(all.asked, request.Model)
	all.got = append(all.got, request)
	script := all.scripts[request.Model]
	now := script[0]
	if len(script) > 1 {
		all.scripts[request.Model] = script[1:]
	}
	all.lock.Unlock()

	select {
	case <-time.After(now.firstWord):
	case <-ctx.Done():
		return nil, &providers.Failure{Kind: providers.CallerLeft, Provider: provider.name}
	}
	if now.fails != "" {
		return nil, &providers.Failure{Kind: now.fails, Provider: provider.name, RetryAfter: now.rest, Explanation: now.explains, Status: now.status}
	}
	if now.stream != nil {
		return now.stream, nil
	}
	if now.chunks != nil {
		return &pretendStream{ctx: ctx, all: all, chunks: now.chunks}, nil
	}
	stream := &pretendStream{ctx: ctx, all: all, breaksOff: now.breaksOff, calls: now.calls, words: []string{"It ", "is ", "on ", "its ", "way."}}
	stream.usage = chat.Usage{PromptTokens: 5, CompletionTokens: 2, TotalTokens: 7}
	if now.says != "" {
		stream.words = strings.SplitAfter(now.says, " ")
	}
	if now.usage != nil {
		stream.usage = *now.usage
	}
	return stream, nil
}

type pretendStream struct {
	ctx        context.Context
	usage      chat.Usage
	beforeWord func(number int) // nil: nothing
	calls      string
	chunks     []chat.Chunk
	all        *pretendProviders
	words      []string
	said       int
	breaksOff  bool
}

func (stream *pretendStream) Next() (chat.Chunk, error) {
	stream.said++
	if stream.beforeWord != nil {
		stream.beforeWord(stream.said)
	}
	if stream.ctx.Err() != nil {
		return chat.Chunk{}, &providers.Failure{Kind: providers.CallerLeft}
	}
	if stream.chunks != nil {
		if stream.said > len(stream.chunks) {
			return chat.Chunk{}, io.EOF
		}
		return stream.chunks[stream.said-1], nil
	}
	if stream.calls != "" && stream.said == 1 {
		first, call := 0, chat.ToolCall{ID: "1", Function: chat.CalledFunction{Name: "find", Arguments: stream.calls}}
		call.Index = &first
		stream.words = nil
		stream.said = 0
		stream.calls = ""
		return chat.Chunk{Choices: []chat.ChunkChoice{{Delta: chat.Delta{ToolCalls: []chat.ToolCall{call}}}}}, nil
	}
	switch {
	case stream.breaksOff && stream.said > 2:
		return chat.Chunk{}, &providers.Failure{Kind: providers.BrokenAnswer}
	case stream.said <= len(stream.words):
		word := stream.words[stream.said-1]
		return chat.Chunk{Model: "the provider's name", Choices: []chat.ChunkChoice{{Delta: chat.Delta{Content: &word}}}}, nil
	case stream.said == len(stream.words)+1:
		end := chat.FinishedSpeaking
		return chat.Chunk{Model: "the provider's name", Choices: []chat.ChunkChoice{{FinishReason: &end}}, Usage: &stream.usage}, nil
	}
	return chat.Chunk{}, io.EOF
}

func (stream *pretendStream) Close() {
	stream.all.lock.Lock()
	defer stream.all.lock.Unlock()
	stream.all.closed++
}

// world is a small platform: the models a, b and c of the providers p-a, p-b and p-c. Their route "default" asks them in
// this order. The model "pretend" is one for test teams only.
type world struct {
	t         *testing.T
	providers *pretendProviders
	pipeline  *Pipeline
	limiter   *pretendLimiter
	book      *pretendBook
	document  config.Document
	cache     *pretendCache // nil: there is none
}

func newWorld(t *testing.T) *world {
	t.Helper()
	world := &world{t: t, providers: &pretendProviders{scripts: map[string][]behaviour{}}, limiter: &pretendLimiter{}, book: &pretendBook{}}
	world.usePlaces(100)
	world.document = config.Document{Format: 1, Version: "1"}
	for position, name := range []string{"a", "b", "c", "pretend"} {
		world.document.Providers = append(world.document.Providers, config.ProviderDocument{Name: "p-" + name, DataLevel: "internal", IsTest: name == "pretend"})
		world.document.Models = append(world.document.Models, config.ModelDocument{
			ID: "model " + name, Name: name, Kind: "chat", Provider: "p-" + name, UpstreamName: "upstream-" + name, SupportsTools: name != "a",
			ContextWindow: 1000, InputPrice: int64(position + 1), OutputPrice: int64(position + 1),
		})
		world.says(name, answers)
	}
	owner := "team"
	world.document.Routes = []config.RouteDocument{
		route("default", nil, "a", "b", "c"),
		route("backwards", &owner, "c", "b", "a"),
		route("for-tests", nil, "pretend"),
		route("mixed", nil, "pretend", "b"),
		route("without-tools", nil, "a"),
		route("empty", nil),
	}
	world.document.Routes[1].Strategy = "weighted"
	world.document.Teams = []config.TeamDocument{
		{ID: "team", DefaultRouteID: "default", PIIMode: "redact", KeepsTexts: true}, {ID: "test-team", DefaultRouteID: "for-tests", IsTest: true, PIIMode: "redact", KeepsTexts: true},
	}
	world.document.Roles = []config.RoleDocument{{ID: "role"}}
	for _, team := range []string{"team", "test-team"} {
		world.document.Keys = append(world.document.Keys, config.KeyDocument{ID: "key of " + team, Hash: team, TeamID: team, RoleID: "role", KeepsTexts: true})
	}
	world.give("team", "a b c", "default backwards for-tests mixed without-tools empty")
	world.give("test-team", "a b c pretend", "default for-tests mixed without-tools empty")
	return world
}

// give replaces what the key of a team may use: these models and routes, and nothing else.
func (world *world) give(team, models, routes string) *config.AccessDocument {
	list := config.AccessDocument{ID: len(world.document.Access) + 1}
	for _, name := range strings.Fields(models) {
		list.Things = append(list.Things, config.ThingDocument{NameDocument: config.NameDocument{Kind: "model", ID: "model " + name, Name: name}, IsAllowed: true})
	}
	for _, name := range strings.Fields(routes) {
		list.Things = append(list.Things, config.ThingDocument{NameDocument: config.NameDocument{Kind: "route", ID: name, Name: name}, IsAllowed: true})
	}
	world.document.Access = append(world.document.Access, list)
	for position := range world.document.Keys {
		if key := &world.document.Keys[position]; key.TeamID == team {
			key.Access = list.ID
		}
	}
	return &world.document.Access[len(world.document.Access)-1]
}

func (world *world) usePlaces(perModel int) {
	world.pipeline = New(Parts{PlacesPerModel: perModel, Limiter: world.limiter, Book: world.book})
}

// switchCacheOn gives the first team a cache.
func (world *world) switchCacheOn() {
	world.cache = &pretendCache{}
	world.document.Teams[0].Cache = &config.CacheDocument{Similarity: 0.9, Seconds: 60}
	for position := range world.document.Routes {
		world.document.Routes[position].IsPersonal = new(false)
	}
	world.pipeline = New(Parts{PlacesPerModel: 100, Limiter: world.limiter, Book: world.book, Cache: world.cache})
}

// pretendLimiter admits everybody, unless the test gives it a refusal or an error.
type pretendLimiter struct {
	lock       sync.Mutex
	refusal    *limits.Refusal
	isDown     bool
	placesLeft *int
	usedUp     string // the subject of a limit with nothing left
	asked      []limits.Ask
	estimates  []limits.Amount
	settled    []limits.Amount
	records    []string
}

func (limiter *pretendLimiter) Admit(_ context.Context, ask limits.Ask) (*limits.Admission, *limits.Refusal, error) {
	limiter.lock.Lock()
	defer limiter.lock.Unlock()
	limiter.asked = append(limiter.asked, ask)
	limiter.estimates = append(limiter.estimates, ask.Estimate)
	switch {
	case ask.IsPart && slices.ContainsFunc(ask.Limits, func(limit config.CountedLimit) bool { return limit.Subject == limiter.usedUp }):
		return nil, &limits.Refusal{Reason: limits.NoMoneyLeft, Period: config.PerDay, Limit: ask.Limits[0].Limit}, nil
	case limiter.isDown:
		return nil, nil, errors.New("Redis is down")
	case limiter.refusal != nil:
		return nil, limiter.refusal, nil
	}
	return &limits.Admission{At: noon, PlacesLeft: limiter.placesLeft}, nil, nil
}

func (limiter *pretendLimiter) Settle(ctx context.Context, _ *limits.Admission, used limits.Amount, record []byte) error {
	if ctx.Err() != nil {
		return ctx.Err()
	}
	limiter.lock.Lock()
	defer limiter.lock.Unlock()
	limiter.settled = append(limiter.settled, used)
	limiter.records = append(limiter.records, string(record))
	if limiter.isDown {
		return errors.New("Redis is down")
	}
	return nil
}

var noon = time.Date(2026, 12, 24, 12, 0, 0, 0, time.UTC)

type pretendBook struct {
	lock    sync.Mutex
	entries []journal.Entry
}

func (book *pretendBook) Add(entry journal.Entry) {
	book.lock.Lock()
	defer book.lock.Unlock()
	book.entries = append(book.entries, entry)
}

func route(name string, team *string, models ...string) config.RouteDocument {
	document := config.RouteDocument{ID: name, TeamID: team, Name: name, Strategy: "cheapest"}
	for position, model := range models {
		document.Targets = append(document.Targets, config.TargetDocument{Model: model, Weight: 1000 >> (10 * position)})
	}
	return document
}

func (world *world) says(model string, script ...behaviour) {
	world.providers.scripts["upstream-"+model] = script
}

// question asks for "model", as the team with this name.
func (world *world) question(team, model string) Question {
	world.t.Helper()
	settings, err := config.Prepare(world.document, config.Credentials{}, world.providers.connect)
	if err != nil {
		world.t.Fatal(err)
	}
	request, problem := chat.ReadRequest(fmt.Appendf(nil, `{"model": %q, "messages": [{"role": "user", "content": "Where is my order?"}]}`, model))
	if problem != nil {
		world.t.Fatal(problem)
	}
	caller := auth.Caller{Key: settings.FindKey(team), Settings: settings}
	return Question{ID: "request", Caller: caller, Request: request, ArrivedAt: time.Now(), Session: "conversation", DataLevel: config.Internal}
}

func (world *world) ask(question Question) (Answer, *chat.Error) {
	world.t.Helper()
	return world.pipeline.Ask(world.t.Context(), question)
}

// asked returns which models were asked since the last time, in order.
func (world *world) asked() string {
	list := strings.ReplaceAll(strings.Join(world.providers.asked, " "), "upstream-", "")
	world.providers.asked = nil
	return list
}

// results describes the attempts:  "a:server_error a:skipped b:answered"
func results(answer Answer) string {
	var list []string
	for _, attempt := range answer.Attempts {
		list = append(list, attempt.Model+":"+attempt.Result)
	}
	return strings.Join(list, " ")
}

func readLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	before, log := slog.Default(), &bytes.Buffer{}
	slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
	t.Cleanup(func() { slog.SetDefault(before) })
	return log
}
