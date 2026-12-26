package tools

import (
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

func TestWhatAToolDoes(t *testing.T) {
	yes, no := true, false
	for _, test := range []struct {
		name     string
		hints    *mcp.ToolAnnotations
		expected config.ToolEffect
	}{
		{"no hints at all", nil, config.UnknownEffect},
		{"it only reads", &mcp.ToolAnnotations{ReadOnlyHint: true, DestructiveHint: &yes}, config.Reads},
		{"it destroys nothing", &mcp.ToolAnnotations{DestructiveHint: &no}, config.Writes},
		{"it destroys", &mcp.ToolAnnotations{DestructiveHint: &yes}, config.Destroys},
		{"it does not say", &mcp.ToolAnnotations{}, config.Destroys},
	} {
		if got := claimedEffect(test.hints); got != test.expected {
			t.Errorf("%s: got %q", test.name, got)
		}
	}
	// What the caller's program hears. It may ask its person before a call that destroys something.
	for effect, expected := range map[config.ToolEffect]string{
		config.Reads: "true false", config.Writes: "false false", config.Destroys: "false true", config.UnknownEffect: "false true",
	} {
		if hints := hintsFor(effect); fmt.Sprint(hints.ReadOnlyHint, " ", *hints.DestructiveHint) != expected {
			t.Errorf("%q: got %+v", effect, hints)
		}
	}
}

func TestAnAnswerWithoutAnEndIsStopped(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, _ *http.Request) {
		var err error
		for err == nil { // until we hang up
			_, err = io.WriteString(response, strings.Repeat("a", 1<<10))
		}
	}))
	defer server.Close()
	outside := &Outside{client: server.Client()}
	tool := &config.Tool{Server: &config.ToolServer{Address: server.URL}, Call: &config.ServiceCall{Method: "GET", Path: "/"}}
	if _, err := outside.Call(t.Context(), tool, config.Secrets{}, []byte(`{}`)); !errors.Is(err, errTooLarge) {
		t.Errorf("got %v", err)
	}
	if err := (&carrier{}).explain(io.EOF); !errors.Is(err, errTooLarge) {
		t.Errorf("no room is left, and it says %v", err)
	}
	roomy, refused := &carrier{}, &carrier{}
	roomy.room.Store(1)
	refused.isRefused.Store(true)
	if err := roomy.explain(io.EOF); err != io.EOF {
		t.Errorf("got %v", err)
	}
	if err := refused.explain(io.EOF); !errors.Is(err, errKeyRefused) {
		t.Errorf("got %v", err)
	}
}

func TestHowLongATokenIsTrusted(t *testing.T) {
	now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	in := func(wait time.Duration) *time.Time { moment := now.Add(wait); return &moment }
	for name, test := range map[string]struct {
		endsAt   *time.Time
		expected time.Duration
	}{
		"it does not end":            {nil, trustToken},
		"it ends in an hour":         {in(time.Hour), trustToken},
		"it ends during a long call": {in(leastTimeLeft + 10*time.Second), 10 * time.Second},
	} {
		tokens := &tokens{known: map[whose]knownToken{}}
		asha := whose{"shop", "asha"}
		tokens.remember(asha, "a-token", test.endsAt, now)
		if token, isKnown := tokens.recall(asha, now.Add(test.expected-1)); !isKnown || token != "a-token" {
			t.Errorf("%s: it is forgotten too early", name)
		}
		if _, isKnown := tokens.recall(asha, now.Add(test.expected)); isKnown {
			t.Errorf("%s: it is trusted for too long", name)
		}
	}

	full := &tokens{known: map[whose]knownToken{}}
	for number := range mostTokens + 1 {
		full.remember(whose{"shop", fmt.Sprint(number)}, "a-token", nil, now)
		if number == mostTokens-1 && len(full.known) != mostTokens {
			t.Errorf("%d are remembered", len(full.known))
		}
	}
	if len(full.known) != 1 {
		t.Errorf("the memory grows to %d", len(full.known))
	}
}

func TestWhatARefusalSaysInItsHeaders(t *testing.T) {
	for _, test := range []struct {
		problem          *chat.Error
		retry, challenge string
	}{
		{&chat.Error{Status: http.StatusTooManyRequests, RetryAfter: 1200 * time.Millisecond}, "2", ""},
		{&chat.Error{Status: http.StatusUnauthorized}, "", "Bearer"},
		{&chat.Error{Status: http.StatusForbidden}, "", ""},
	} {
		response := httptest.NewRecorder()
		refuse(response, test.problem)
		header := response.Header()
		if response.Code != test.problem.Status || header.Get("Retry-After") != test.retry || header.Get("WWW-Authenticate") != test.challenge {
			t.Errorf("got %d %v", response.Code, header)
		}
	}
}

// Some programs only read the first page of a list. So everything is on it.
func TestAllToolsAreOnOnePage(t *testing.T) {
	var tools []config.OfferedTool
	for _, name := range []string{"find", "cancel", "refund"} {
		tools = append(tools, config.OfferedTool{Name: name, Tool: &config.Tool{InputSchema: []byte(`{"type": "object"}`)}})
	}
	door := (&Server{}).openDoor(visit{door: &config.ToolDoor{Name: "orders"}, tools: tools})
	ours, theirs := mcp.NewInMemoryTransports()
	if _, err := door.Connect(t.Context(), ours, nil); err != nil {
		t.Fatal(err)
	}
	session, err := mcp.NewClient(ourselves, nil).Connect(t.Context(), theirs, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer session.Close()
	if list, err := session.ListTools(t.Context(), nil); err != nil || len(list.Tools) != len(tools) || list.NextCursor != "" {
		t.Errorf("got %+v, %v", list, err)
	}
}
