// Package providers_test connects the provider adapter to the mock provider over a real network connection.
//
// What the adapter makes of an answer is tested beside its code. Here is only what a pretend network cannot show.
package providers_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/mockprovider"
	"tomato-ai-platform/gateway/internal/providers"
)

func startMockProvider(t *testing.T) *httptest.Server {
	t.Helper()
	server := httptest.NewServer(mockprovider.NewServer(mockprovider.Settings{}))
	t.Cleanup(server.Close)
	return server
}

func connect(address string) *providers.OpenAIFormat {
	return providers.NewOpenAIFormat(providers.Account{Name: "mock", BaseURL: address + "/v1", Key: "invented-key"}, providers.NewClient(), providers.DefaultTimeLimits)
}

func ask(t *testing.T, model string) chat.Request {
	t.Helper()
	body := fmt.Sprintf(`{"model":%q,"messages":[{"role":"user","content":"Hello"}],"tools":[{"type":"function","function":{"name":"lookup_order"}}]}`, model)
	request, problem := chat.ReadRequest([]byte(body))
	if problem != nil {
		t.Fatal(problem)
	}
	return request
}

// readToTheEnd returns the text of a stream and the error that ended it.
func readToTheEnd(stream providers.Stream) (text string, err error) {
	defer stream.Close()
	for {
		chunk, err := stream.Next()
		if err != nil {
			return text, err
		}
		for _, choice := range chunk.Choices {
			if choice.Delta.Content != nil {
				text += *choice.Delta.Content
			}
		}
	}
}

func expectKind(t *testing.T, err error, kind providers.FailureKind) {
	t.Helper()
	failure, ok := errors.AsType[*providers.Failure](err)
	if !ok || failure.Kind != kind {
		t.Errorf("got %v, expected %q", err, kind)
	}
}

func TestBothFormsOfAnAnswer(t *testing.T) {
	const fixedAnswer = "This is a fixed answer from the mock provider."
	provider := connect(startMockProvider(t).URL)

	answer, err := askForWhole(t.Context(), provider, ask(t, "mock-ok"))
	if err != nil {
		t.Fatal(err)
	}
	if text := *answer.Choices[0].Message.Content; text != fixedAnswer {
		t.Errorf("the whole answer is %q", text)
	}

	stream, err := provider.Stream(t.Context(), ask(t, "mock-ok"))
	if err != nil {
		t.Fatal(err)
	}
	if text, err := readToTheEnd(stream); text != fixedAnswer || err != io.EOF {
		t.Errorf("the streamed answer is %q, ending with %v", text, err)
	}
}

func TestEachFailureOfTheMockProvider(t *testing.T) {
	provider := connect(startMockProvider(t).URL)
	expected := map[string]providers.FailureKind{
		"mock-error-429":     providers.RateLimited,
		"mock-error-500":     providers.ServerError,
		"no-such-model":      providers.OurMistake,
		"mock-breaks-midway": providers.BrokenAnswer,
	}
	for model, kind := range expected {
		t.Run(model, func(t *testing.T) {
			_, err := askForWhole(t.Context(), provider, ask(t, model))
			expectKind(t, err, kind)

			stream, err := provider.Stream(t.Context(), ask(t, model))
			if err == nil {
				_, err = readToTheEnd(stream)
			}
			expectKind(t, err, kind)
		})
	}
}

func TestNobodyListens(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	address := "http://" + listener.Addr().String()
	listener.Close() // the address was free a moment ago, so nobody answers there now

	_, err = askForWhole(t.Context(), connect(address), ask(t, "mock-ok"))
	expectKind(t, err, providers.Unreachable)
}

// A provider keeps working, and we keep paying, until it learns that nobody listens any more.
func TestTheProviderNoticesThatTheCallerLeft(t *testing.T) {
	noticed := make(chan struct{})
	server := httptest.NewServer(http.HandlerFunc(func(_ http.ResponseWriter, request *http.Request) {
		_, _ = io.Copy(io.Discard, request.Body) // Go notices a closed connection only after the body is read
		<-request.Context().Done()
		close(noticed)
	}))
	defer server.Close()

	ctx, leave := context.WithTimeout(t.Context(), 100*time.Millisecond)
	defer leave()
	_, err := connect(server.URL).Stream(ctx, ask(t, "mock-ok"))
	expectKind(t, err, providers.CallerLeft)

	select {
	case <-noticed:
	case <-time.After(5 * time.Second):
		t.Error("the provider never noticed")
	}
}

func TestARedirectIsNotFollowed(t *testing.T) {
	var visits atomic.Int32
	elsewhere := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { visits.Add(1) }))
	defer elsewhere.Close()
	server := httptest.NewServer(http.RedirectHandler(elsewhere.URL, http.StatusTemporaryRedirect))
	defer server.Close()

	_, err := askForWhole(t.Context(), connect(server.URL), ask(t, "mock-ok"))
	expectKind(t, err, providers.OurMistake)
	if visits.Load() != 0 {
		t.Error("the question was sent to another address")
	}
}

// Opening a connection to a real provider takes longer than all our own work together.
func TestConnectionsAreUsedAgain(t *testing.T) {
	const callers, rounds = 50, 4
	var opened atomic.Int32
	server := httptest.NewUnstartedServer(mockprovider.NewServer(mockprovider.Settings{FirstWordDelay: 20 * time.Millisecond}))
	server.Config.ConnState = func(_ net.Conn, state http.ConnState) {
		if state == http.StateNew {
			opened.Add(1)
		}
	}
	server.Start()
	defer server.Close()

	provider := connect(server.URL)
	for range rounds {
		var everybody sync.WaitGroup
		for range callers {
			everybody.Go(func() {
				stream, err := provider.Stream(t.Context(), ask(t, "mock-ok"))
				if err != nil {
					t.Error(err)
					return
				}
				if _, err := readToTheEnd(stream); err != io.EOF {
					t.Error(err)
				}
			})
		}
		everybody.Wait()
	}
	// A few more than 50 are normal, because the end of one answer can overlap with the next question. Without reuse it
	// would be 200.
	if count := opened.Load(); count > 2*callers {
		t.Errorf("%d callers opened %d connections in %d rounds", callers, count, rounds)
	}
}

// The mock provider writes down what it received, so this is what really left us.
func TestOurOwnFieldsStayWithUs(t *testing.T) {
	server := startMockProvider(t)
	request := ask(t, "mock-ok")
	request.Tomato = &chat.Extension{}
	if _, err := askForWhole(t.Context(), connect(server.URL), request); err != nil {
		t.Fatal(err)
	}

	answer, err := http.Get(server.URL + "/mock/requests")
	if err != nil {
		t.Fatal(err)
	}
	defer answer.Body.Close()
	var list struct {
		Requests []struct {
			Body string `json:"body"` // JSON inside a text, exactly as it arrived
		} `json:"requests"`
	}
	text, err := io.ReadAll(answer.Body)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(text, &list); err != nil || len(list.Requests) != 1 {
		t.Fatalf("the list is %s (%v)", text, err)
	}
	var fields map[string]any
	if err := json.Unmarshal([]byte(list.Requests[0].Body), &fields); err != nil {
		t.Fatalf("the body is %s (%v)", list.Requests[0].Body, err)
	}
	if _, isThere := fields["tomato"]; isThere || fields["tools"] == nil {
		t.Errorf("the provider received %v", fields)
	}
}

// askForWhole asks for an answer in one piece, as the pipeline does.
func askForWhole(ctx context.Context, provider providers.Provider, request chat.Request) (chat.Completion, error) {
	stream, err := provider.Stream(ctx, request)
	if err != nil {
		return chat.Completion{}, err
	}
	defer stream.Close()
	return providers.Collect(stream)
}

func TestACustomModelInOurOwnNetworkIsNotAsked(t *testing.T) {
	var connections atomic.Int64
	server := httptest.NewUnstartedServer(mockprovider.NewServer(mockprovider.Settings{}))
	server.Config.ConnState = func(_ net.Conn, state http.ConnState) {
		if state == http.StateNew {
			connections.Add(1)
		}
	}
	server.Start()
	t.Cleanup(server.Close)
	_, port, err := net.SplitHostPort(server.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}

	// The second one is a name. Only when it is looked up does it turn out to be this computer.
	for _, address := range []string{server.URL, "http://localhost:" + port, "http://[::ffff:127.0.0.1]:" + port} {
		model := func(client *http.Client) *providers.OpenAIFormat {
			return providers.NewOpenAIFormat(providers.Account{Name: "custom", BaseURL: address + "/v1", Key: "invented-key"}, client, providers.DefaultTimeLimits)
		}
		_, err := model(providers.NewClientForCustomModels(false)).Stream(t.Context(), ask(t, "mock-ok"))
		if failure, ok := errors.AsType[*providers.Failure](err); !ok || failure.Kind != providers.Unreachable {
			t.Errorf("%s: got %v", address, err)
		}
		if connections.Load() != 0 {
			t.Fatalf("%s: we were connected", address)
		}
	}

	allowed := providers.NewOpenAIFormat(providers.Account{Name: "custom", BaseURL: server.URL + "/v1"}, providers.NewClientForCustomModels(true), providers.DefaultTimeLimits)
	stream, err := allowed.Stream(t.Context(), ask(t, "mock-ok"))
	if err != nil {
		t.Fatalf("with the switch for development: %v", err)
	}
	if text, err := readToTheEnd(stream); err != io.EOF || text == "" {
		t.Errorf("got %q and %v", text, err)
	}
}
