package tools

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json/v2"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"sync"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/mockprovider"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

const (
	ourKey     = "tmt_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	strangeKey = "tmt_BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB" // of another team, without access
	modelsKey  = "tmt_CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC" // of our team, but only for models
	reportKey  = "tmt_DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD" // the same, but only for our own server
)

// passKey signs passes, as the control plane does.
var passKey = ed25519.NewKeyFromSeed([]byte(strings.Repeat("p", ed25519.SeedSize)))

// passFor makes a pass for our agent, for example with  "sub":"asha","team":"ours",  if it works for a person.
func passFor(person string) string {
	encode := base64.RawURLEncoding.EncodeToString
	content := encode([]byte(`{"alg":"EdDSA","kid":"k","typ":"tomato-pass+jwt"}`)) + "." + encode([]byte(`{`+person+`"agent":"helper","exp":32503680000}`))
	return content + "." + encode(ed25519.Sign(passKey, []byte(content)))
}

// world is a gateway for tools, in front of the pretend shop.
type world struct {
	address string
	shop    string

	lock     sync.Mutex
	traces   []records.Trace
	policies []config.PolicyDocument
	groups   []config.GuardrailGroupDocument
	rules    []config.ToolRuleDocument
	people   pipeline.Approvals
	level    string // the most sensitive data that the shop may get
	limiter  countingLimiter
	runtime  string // the address of the agent runtime
	reports  string // the address of the control plane
	rights   []string
	personal string // what happens with personal data in our team
}

func (world *world) Add(trace records.Trace) {
	world.lock.Lock()
	defer world.lock.Unlock()
	world.traces = append(world.traces, trace)
}

func (world *world) FetchSettings(context.Context, string) (*config.Document, error) {
	schema := []byte(`{"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}`)
	key := func(id, secret, team string, uses ...string) config.KeyDocument {
		digest := sha256.Sum256([]byte(secret))
		list := map[string]int{"ours": 1, "strangers": 2}[team]
		perMinute := 60
		return config.KeyDocument{ID: id, Hash: hex.EncodeToString(digest[:]), TeamID: team, RoleID: "role", Uses: uses, Access: list, RPMLimit: &perMinute}
	}
	return &config.Document{
		Format: 1, Version: "1",
		Routes: []config.RouteDocument{{ID: "route", Name: "default", Strategy: "cheapest"}},
		Roles:  []config.RoleDocument{{ID: "role", Permissions: world.rights}},
		Teams: []config.TeamDocument{
			{ID: "ours", DefaultRouteID: "route", PIIMode: world.personal}, {ID: "strangers", DefaultRouteID: "route", PIIMode: "redact"},
		},
		Keys: []config.KeyDocument{key("1", ourKey, "ours", "tools"), key("2", strangeKey, "strangers", "tools"), key("3", modelsKey, "ours", "models"), key("4", reportKey, "ours", "reports")},
		Access: []config.AccessDocument{
			{ID: 1, Things: []config.ThingDocument{
				{NameDocument: config.NameDocument{Kind: "tool", ID: "find", Name: "shop/find_order"}, IsAllowed: true},
				{NameDocument: config.NameDocument{Kind: "tool", ID: "cancel", Name: "shop/cancel_order"}},
				{NameDocument: config.NameDocument{Kind: "tool_server", ID: "chosen", Name: "support"}, IsAllowed: true},
				{NameDocument: config.NameDocument{Kind: "tool", ID: "policies", Name: "policies/search"}, IsAllowed: true},
			}},
			{ID: 2, Things: []config.ThingDocument{
				{NameDocument: config.NameDocument{Kind: "tool", ID: "policies", Name: "policies/search"}},
			}},
		},
		ToolServers: []config.ToolServerDocument{{
			ID: "shop", Name: "shop", URL: world.shop, DataLevel: world.level, Tools: []config.ToolDocument{
				{ID: "cancel", Name: "cancel_order", Description: "Cancels", InputSchema: schema, Effect: "destroy"},
				{ID: "find", Name: "find_order", Description: "Our own words", InputSchema: schema, Effect: "read"},
			},
		}, {
			ID: "policies", Name: "policies", DataLevel: "restricted", IsKnowledge: true, Tools: []config.ToolDocument{
				{ID: "policies", Name: "search", InputSchema: []byte(`{"type": "object", "properties": {"question": {"type": "string"}}}`), Effect: "read"},
			},
		}},
		VirtualServers: []config.VirtualServerDocument{{ID: "chosen", Name: "support", Tools: []config.VirtualToolDocument{
			{Name: "look_up", ToolID: "find"}, {Name: "gone", ToolID: "of a server that is switched off"},
		}}},
		Agents: []config.AgentDocument{{ID: "helper", Name: "order-helper", TeamID: "ours", RoleID: "role", Access: 1}},
		Members: []config.MemberDocument{
			{TeamID: "ours", PersonID: "asha", RoleID: "role", Access: 1}, {TeamID: "strangers", PersonID: "ravi", RoleID: "role", Access: 2},
		},
		PassKeys: []config.PassKeyDocument{{ID: "k", PublicKey: passKey.Public().(ed25519.PublicKey)}},
		Policies: world.policies, GuardrailGroups: world.groups, ToolRules: world.rules,
	}, nil
}

// countingLimiter notes under which name a call is counted.
type countingLimiter struct {
	lock    sync.Mutex
	names   []string
	refusal *limits.Refusal
	problem error
}

func (limiter *countingLimiter) Admit(_ context.Context, ask limits.Ask) (*limits.Admission, *limits.Refusal, error) {
	limiter.lock.Lock()
	defer limiter.lock.Unlock()
	limiter.names = append(limiter.names, ask.Key.CountsAs)
	if limiter.problem != nil || limiter.refusal != nil {
		return nil, limiter.refusal, limiter.problem
	}
	return &limits.Admission{}, nil, nil
}

func (*countingLimiter) Settle(context.Context, *limits.Admission, limits.Amount, []byte) error {
	return nil
}

type noBook struct{}

func (noBook) Add(journal.Entry) {}

func start(t *testing.T, change func(*world)) *world {
	t.Helper()
	shop := httptest.NewServer(mockprovider.NewServer(mockprovider.Settings{}))
	t.Cleanup(shop.Close)
	world := &world{shop: shop.URL + "/mcp", level: "restricted", personal: "redact", rights: []string{"tools.use", "knowledge.use", "report_keys.create"}}
	change(world)
	store := config.NewStore(world, func(document config.Document) (*config.Settings, error) {
		return config.Prepare(document, config.Credentials{}, func(config.ProviderDocument, config.Secrets) providers.Provider { return nil })
	})
	server := NewServer(Parts{
		Settings: store, Traces: world,
		Pipeline: pipeline.New(pipeline.Parts{PlacesPerModel: 1, Limiter: &world.limiter, Book: noBook{}, Approvals: world.people}),
		Token:    "the-token", Client: providers.NewClientForCustomModels(true), Requests: 10, PerTeam: 10,
		Knowledge: &Knowledge{Client: http.DefaultClient, Address: world.runtime, Token: "the-token"},
		Reports:   &Reports{Client: http.DefaultClient, Address: world.reports, Token: "the-token"},
	})
	front := httptest.NewServer(server.Handler())
	t.Cleanup(front.Close)
	world.address = front.URL
	return world
}

func asItIs(*world) {}

// carryKey is a caller's program that adds its key.
type carryKey string

func (key carryKey) RoundTrip(request *http.Request) (*http.Response, error) {
	request = request.Clone(request.Context())
	request.Header.Set("Authorization", "Bearer "+string(key))
	return http.DefaultTransport.RoundTrip(request)
}

// connect is what an agent or an editor does.
func (world *world) connect(t *testing.T, server, key string) (*mcp.ClientSession, error) {
	t.Helper()
	client := mcp.NewClient(&mcp.Implementation{Name: "a-test", Version: "1"}, nil)
	session, err := client.Connect(t.Context(), &mcp.StreamableClientTransport{
		Endpoint: world.address + "/mcp/" + server, HTTPClient: &http.Client{Transport: carryKey(key)}, DisableStandaloneSSE: true, MaxRetries: -1,
	}, nil)
	if err == nil {
		t.Cleanup(func() { _ = session.Close() })
	}
	return session, err
}

func (world *world) call(t *testing.T, server, tool string, arguments map[string]any) (string, bool) {
	t.Helper()
	result := world.callWith(t, ourKey, server, tool, arguments)
	return result.Content[0].(*mcp.TextContent).Text, result.IsError
}

func (world *world) callWith(t *testing.T, key, server, tool string, arguments map[string]any) *mcp.CallToolResult {
	t.Helper()
	session, err := world.connect(t, server, key)
	if err != nil {
		t.Fatal(err)
	}
	result, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: tool, Arguments: arguments})
	if err != nil {
		t.Fatal(err)
	}
	return result
}

func TestACallerSeesAndUsesOnlyTheirTools(t *testing.T) {
	world := start(t, asItIs)
	session, err := world.connect(t, "shop", ourKey)
	if err != nil {
		t.Fatal(err)
	}
	list, err := session.ListTools(t.Context(), nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(list.Tools) != 1 || list.Tools[0].Name != "find_order" || list.Tools[0].Description != "Our own words" || !list.Tools[0].Annotations.ReadOnlyHint {
		t.Errorf("they see %+v", list.Tools)
	}
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-1"}); isError || !strings.Contains(text, "TF-1 was delivered") {
		t.Errorf("the tool said %q", text)
	}
	if _, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: "cancel_order", Arguments: map[string]any{"order_id": "TF-1"}}); err == nil {
		t.Error("a tool that they may not use was used")
	}
}

func TestAVirtualServerHasItsOwnNames(t *testing.T) {
	world := start(t, asItIs)
	if text, isError := world.call(t, "support", "look_up", map[string]any{"order_id": "TF-2"}); isError || !strings.Contains(text, "TF-2 was delivered") {
		t.Errorf("the tool said %q", text)
	}
	if trace := world.traces[0]; trace.Kind != "tool" || *trace.ServedModel != "find_order" || trace.Route != "support" {
		t.Errorf("the trace is %+v", trace)
	}
}

func TestWhoMayNotEnter(t *testing.T) {
	world := start(t, asItIs)
	for _, testCase := range []struct {
		name, server, key string
		status            int
	}{
		{"no such server", "nothing", ourKey, http.StatusNotFound},
		{"a server of another team looks the same", "shop", strangeKey, http.StatusNotFound},
		{"a wrong key", "shop", "tmt_wrong", http.StatusUnauthorized},
		{"a key that is only for models", "shop", modelsKey, http.StatusForbidden},
		{"a report key at another server", "shop", reportKey, http.StatusForbidden},
		{"a key for tools at our own server", "tomato", ourKey, http.StatusForbidden},
		{"a wrong key at our own server", "tomato", "tmt_wrong", http.StatusUnauthorized},
	} {
		request, _ := http.NewRequestWithContext(t.Context(), http.MethodPost, world.address+"/mcp/"+testCase.server, strings.NewReader("{}"))
		request.Header.Set("Authorization", "Bearer "+testCase.key)
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		_ = response.Body.Close()
		if response.StatusCode != testCase.status {
			t.Errorf("%s: %d in place of %d", testCase.name, response.StatusCode, testCase.status)
		}
	}
}

func TestPersonalDataMakesACallConfidential(t *testing.T) {
	world := start(t, func(world *world) { world.level = "internal" })
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "asha@example.com"}); !isError || !strings.Contains(text, "confidential") {
		t.Errorf("the tool said %q", text)
	}
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-3"}); isError {
		t.Errorf("a call without personal data was refused: %q", text)
	}
}

func TestATraceHasNoPersonalData(t *testing.T) {
	world := start(t, asItIs)
	text, _ := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-4 of asha@example.com"})
	if !strings.Contains(text, "98765 43210") || !strings.Contains(text, "asha@example.com") {
		t.Errorf("the caller got %q", text) // they may see it: they have the tool
	}
	written, err := json.Marshal(world.traces)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(written), "43210") || strings.Contains(string(written), "asha@") || !strings.Contains(string(written), "TF-4") {
		t.Errorf("the trace is %s", written)
	}
	if want := []string{"1/tools"}; !slices.Equal(world.limiter.names, want) {
		t.Errorf("counted as %v", world.limiter.names)
	}
}

func TestAToolThatSaysNo(t *testing.T) {
	world := start(t, asItIs)
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-0"}); !isError || text != "There is no order TF-0." {
		t.Errorf("the tool said %q", text)
	}
	if code := world.traces[0].ErrorCode; code == nil || *code != "tool_error" {
		t.Errorf("the trace has the code %v", code)
	}
}

func TestAServerThatIsDown(t *testing.T) {
	world := start(t, func(world *world) { world.shop = "http://127.0.0.1:1/mcp" })
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-1"}); !isError || !strings.Contains(text, `"shop" did not answer`) {
		t.Errorf("the caller got %q", text)
	}
}

// The console sends one call without the greeting of the protocol.
func TestACallWithoutAGreeting(t *testing.T) {
	world := start(t, asItIs)
	body := `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"find_order","arguments":{"order_id":"TF-5"}}}`
	request, _ := http.NewRequestWithContext(t.Context(), http.MethodPost, world.address+"/mcp/shop", strings.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+ourKey)
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Accept", "application/json, text/event-stream")
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	text, _ := io.ReadAll(response.Body)
	if response.StatusCode != http.StatusOK || !strings.Contains(string(text), "TF-5 was delivered") {
		t.Errorf("%d: %s", response.StatusCode, text)
	}
}

func TestLookingAtAServer(t *testing.T) {
	world := start(t, asItIs)
	look := func(address, token string) (int, lookAnswer) {
		request, _ := http.NewRequestWithContext(t.Context(), http.MethodPost, world.address+"/internal/look", strings.NewReader(`{"url": "`+address+`"}`))
		request.Header.Set("Authorization", "Bearer "+token)
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		var answer lookAnswer
		if err := json.UnmarshalRead(response.Body, &answer); err != nil {
			t.Fatal(err)
		}
		return response.StatusCode, answer
	}
	_, answer := look(world.shop, "the-token")
	effects := map[string]config.ToolEffect{}
	for _, tool := range answer.Tools {
		effects[tool.Name] = tool.Effect
	}
	if effects["find_order"] != config.Reads || effects["cancel_order"] != config.Destroys || effects["write_note"] != config.UnknownEffect {
		t.Errorf("the effects are %v", effects)
	}
	if _, answer := look(world.shop+"-with-key", "the-token"); !strings.Contains(answer.Problem, "refuses our key") {
		t.Errorf("without a key it says %q", answer.Problem)
	}
	if _, answer := look(world.address, "the-token"); !strings.Contains(answer.Problem, "does not answer as a tool server") {
		t.Errorf("for another address it says %q", answer.Problem)
	}
	if status, _ := look(world.shop, "a-wrong-token"); status != http.StatusUnauthorized {
		t.Errorf("without our token the status is %d", status)
	}
}

func TestHintsAboutHeadersAreTakenOut(t *testing.T) {
	got := withoutHeaderHints(map[string]any{"properties": map[string]any{"region": map[string]any{"type": "string", "x-mcp-header": "Region"}}})
	text, _ := json.Marshal(got)
	if string(text) != `{"properties":{"region":{"type":"string"}}}` {
		t.Errorf("left: %s", text)
	}
}

func TestPoliciesLookAtACallAndAtItsResult(t *testing.T) {
	policy := func(place string, check config.CheckDocument) func(*world) {
		return func(world *world) {
			world.groups = []config.GuardrailGroupDocument{{ID: "group", Name: "group", Checks: []config.CheckDocument{check}}}
			world.policies = []config.PolicyDocument{{ID: "policy", Name: "our rule", GroupID: "group", IsForAll: true, Places: []string{place}}}
		}
	}
	world := start(t, policy("before_tool", config.CheckDocument{Kind: "words", WhenFound: "refuse", List: []string{"TF-6"}}))
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-6"}); !isError || strings.Contains(text, "delivered") {
		t.Errorf("before the call: the caller got %q", text)
	}
	world = start(t, policy("after_tool", config.CheckDocument{Kind: "words", WhenFound: "hide", List: []string{"Verma"}}))
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-6"}); isError || strings.Contains(text, "Verma") || !strings.Contains(text, "delivered") {
		t.Errorf("after the call: the caller got %q", text)
	}
	world = start(t, policy("after_tool", config.CheckDocument{Kind: "words", WhenFound: "refuse", List: []string{"Verma"}}))
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-6"}); !isError || strings.Contains(text, "delivered") {
		t.Errorf("a refused result: the caller got %q", text)
	}
	if trace, _ := json.Marshal(world.traces); strings.Contains(string(trace), "Verma") {
		t.Errorf("the trace has what was refused: %s", trace)
	}
}

func TestATeamThatSendsNoPersonalData(t *testing.T) {
	world := start(t, func(world *world) { world.personal = "block" })
	if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "asha@example.com"}); !isError || strings.Contains(text, "delivered") || len(world.traces[0].Attempts) != 0 {
		t.Errorf("the caller got %q", text)
	}
}

// Nothing happens at the tool in either case. Without Redis nobody knows whether this call is one too many.
func TestCallsOfToolsHaveALimit(t *testing.T) {
	for name, change := range map[string]func(*countingLimiter){
		"too many": func(limiter *countingLimiter) { limiter.refusal = &limits.Refusal{Reason: limits.TooManyRequests} },
		"no Redis": func(limiter *countingLimiter) { limiter.problem = errors.New("nobody is there") },
	} {
		world := start(t, func(world *world) { change(&world.limiter) })
		if text, isError := world.call(t, "shop", "find_order", map[string]any{"order_id": "TF-1"}); !isError || strings.Contains(text, "delivered") || len(world.traces[0].Attempts) != 0 {
			t.Errorf("%s: the caller got %q", name, text)
		}
	}
}

// A policy sees everything that a model could read, and what it takes out is gone everywhere.
func TestEveryKindOfTextInAResult(t *testing.T) {
	result := &mcp.CallToolResult{
		Content: []mcp.Content{
			&mcp.TextContent{Text: "one"}, &mcp.ImageContent{Data: []byte("x"), MIMEType: "image/png"},
			&mcp.EmbeddedResource{Resource: &mcp.ResourceContents{URI: "file:///a", Text: "two"}}, &mcp.TextContent{Text: "three"},
		},
		StructuredContent: map[string]any{"name": "four"},
	}
	texts := textsOf(result)
	if want := []string{"one", "two", "three", `{"name":"four"}`}; !slices.Equal(texts, want) {
		t.Fatalf("got %q", texts)
	}
	clean, _ := json.Marshal(withTexts(result, []string{"1", "2", "3", `{"name":"4"}`}))
	for _, gone := range []string{"one", "two", "three", "four"} {
		if strings.Contains(string(clean), gone) {
			t.Errorf("%q is still in %s", gone, clean)
		}
	}
	for _, there := range []string{`"text":"1"`, `"text":"2"`, `"text":"3"`, `{"name":"4"}`, "image/png", "file:///a"} {
		if !strings.Contains(string(clean), there) {
			t.Errorf("%q is missing in %s", there, clean)
		}
	}
	if got := withTexts(result, []string{"1", "2", "3", `{"name": [REMOVED]}`}); got.StructuredContent != nil {
		t.Errorf("something that is no JSON was passed on: %v", got.StructuredContent)
	}
	if original := result.Content[2].(*mcp.EmbeddedResource).Resource.Text; original != "two" {
		t.Errorf("the original was changed: %q", original)
	}
}

func TestAGatewayForToolsSaysWhetherItIsReady(t *testing.T) {
	server := NewServer(Parts{Settings: config.NewStore(&world{}, nil)})
	ask := func() int {
		answer := httptest.NewRecorder()
		server.sayReady(answer, nil)
		return answer.Code
	}
	if ask() != http.StatusServiceUnavailable {
		t.Error("it is ready without settings")
	}
}
