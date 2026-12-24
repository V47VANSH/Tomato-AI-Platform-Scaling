package pipeline

import (
	"context"
	"fmt"
	"io"
	"strings"
	"sync"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

// What one attempt with a pretend provider does.
type behaviour struct {
	fails     providers.FailureKind // before the first word. Empty: it answers
	rest      time.Duration         // the advice in Retry-After
	explains  string
	firstWord time.Duration
	breaksOff bool // after two words
}

var answers = behaviour{firstWord: time.Second}

// pretendProviders stand in for all providers. Each model follows its own script: the first behaviour for the first
// attempt, and so on. The last one is repeated.
type pretendProviders struct {
	lock    sync.Mutex
	scripts map[string][]behaviour // by the provider's name for the model
	asked   []string
	closed  int
}

func (all *pretendProviders) connect(name, _, _ string) providers.Provider {
	return &pretendProvider{name: name, all: all}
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
		return nil, &providers.Failure{Kind: now.fails, Provider: provider.name, RetryAfter: now.rest, Explanation: now.explains}
	}
	return &pretendStream{all: all, breaksOff: now.breaksOff, words: []string{"It ", "is ", "on ", "its ", "way."}}, nil
}

type pretendStream struct {
	all       *pretendProviders
	words     []string
	said      int
	breaksOff bool
}

func (stream *pretendStream) Next() (chat.Chunk, error) {
	stream.said++
	switch {
	case stream.breaksOff && stream.said > 2:
		return chat.Chunk{}, &providers.Failure{Kind: providers.BrokenAnswer}
	case stream.said <= len(stream.words):
		word := stream.words[stream.said-1]
		return chat.Chunk{Model: "the provider's name", Choices: []chat.ChunkChoice{{Delta: chat.Delta{Content: &word}}}}, nil
	case stream.said == len(stream.words)+1:
		return chat.Chunk{Model: "the provider's name", Choices: []chat.ChunkChoice{}, Usage: &chat.Usage{TotalTokens: 7}}, nil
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
	document  config.Document
}

func newWorld(t *testing.T) *world {
	t.Helper()
	world := &world{t: t, providers: &pretendProviders{scripts: map[string][]behaviour{}}, pipeline: New(100)}
	world.document = config.Document{Format: 1, Version: "1"}
	for position, name := range []string{"a", "b", "c", "pretend"} {
		world.document.Providers = append(world.document.Providers, config.ProviderDocument{Name: "p-" + name, IsTest: name == "pretend"})
		world.document.Models = append(world.document.Models, config.ModelDocument{
			Name: name, Provider: "p-" + name, UpstreamName: "upstream-" + name, SupportsTools: name != "a",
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
		{ID: "team", DefaultRouteID: "default", PIIMode: "redact"}, {ID: "test-team", DefaultRouteID: "for-tests", IsTest: true, PIIMode: "redact"},
	}
	world.document.Roles = []config.RoleDocument{{ID: "role"}}
	for _, team := range []string{"team", "test-team"} {
		world.document.Keys = append(world.document.Keys, config.KeyDocument{ID: "key of " + team, Hash: team, TeamID: team, RoleID: "role"})
	}
	return world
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
	settings, err := config.Prepare(world.document, func(string) string { return "" }, world.providers.connect)
	if err != nil {
		world.t.Fatal(err)
	}
	request, problem := chat.ReadRequest(fmt.Appendf(nil, `{"model": %q, "messages": [{"role": "user", "content": "Where is my order?"}]}`, model))
	if problem != nil {
		world.t.Fatal(problem)
	}
	caller := auth.Caller{Key: settings.FindKey(team), Settings: settings}
	return Question{Caller: caller, Request: request, ArrivedAt: time.Now(), Session: "conversation"}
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
