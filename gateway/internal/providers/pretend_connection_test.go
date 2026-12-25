package providers

import (
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// pretendConnection takes the place of the network. It gives one prepared answer and remembers what was asked. Without a
// network, a test about seconds can use a pretend clock and take no time.
type pretendConnection struct {
	status    int
	header    http.Header
	untilHead time.Duration // how long the provider waits before it says anything
	parts     []part
	fails     error // instead of an answer

	asked     *http.Request
	askedBody string
}

// part is a piece of the answer's body.
type part struct {
	wait time.Duration
	text string
	err  error // the connection breaks here
}

// RoundTrip makes pretendConnection fit http.RoundTripper, the part of Go's HTTP client that does the sending.
func (connection *pretendConnection) RoundTrip(request *http.Request) (*http.Response, error) {
	body, err := io.ReadAll(request.Body)
	if err != nil {
		return nil, err
	}
	connection.asked, connection.askedBody = request, string(body)

	if err := waitFor(request, connection.untilHead); err != nil {
		return nil, err
	}
	if connection.fails != nil {
		return nil, connection.fails
	}
	header := connection.header
	if header == nil {
		header = http.Header{}
	}
	status := connection.status
	if status == 0 {
		status = http.StatusOK
	}
	return &http.Response{StatusCode: status, Header: header, Body: &pretendBody{request: request, parts: connection.parts}}, nil
}

type pretendBody struct {
	request *http.Request
	parts   []part
	unread  string
}

func (body *pretendBody) Read(target []byte) (int, error) {
	for body.unread == "" {
		if len(body.parts) == 0 {
			return 0, io.EOF
		}
		next := body.parts[0]
		body.parts = body.parts[1:]
		if err := waitFor(body.request, next.wait); err != nil {
			return 0, err
		}
		if next.err != nil {
			return 0, next.err
		}
		body.unread = next.text
	}
	count := copy(target, body.unread)
	body.unread = body.unread[count:]
	return count, nil
}

func (body *pretendBody) Close() error { return nil }

func waitFor(request *http.Request, wait time.Duration) error {
	select {
	case <-time.After(wait):
		return nil
	case <-request.Context().Done():
		return request.Context().Err()
	}
}

// saying is a connection that gives this answer at once.
func saying(text string) *pretendConnection {
	return &pretendConnection{parts: []part{{text: text}}}
}

func connect(connection *pretendConnection) *OpenAIFormat {
	return NewOpenAIFormat(Account{Name: "groq", BaseURL: "https://provider.example/v1", Key: "invented-key"}, &http.Client{Transport: connection}, DefaultTimeLimits)
}

func question(t *testing.T) chat.Request {
	t.Helper()
	request, problem := chat.ReadRequest([]byte(`{"model":"some-model","messages":[{"role":"user","content":"Hello"}],"seed":7}`))
	if problem != nil {
		t.Fatal(problem)
	}
	return request
}

func readRecording(t *testing.T, name string) string {
	t.Helper()
	text, err := os.ReadFile(filepath.Join("testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	return string(text)
}

// events writes a stream from its pieces.
func events(pieces ...string) string {
	return "data: " + strings.Join(pieces, "\n\ndata: ") + "\n\n"
}

func expectFailure(t *testing.T, err error, kind FailureKind) *Failure {
	t.Helper()
	failure, ok := err.(*Failure)
	if !ok {
		t.Fatalf("got %v (%T), expected a failure", err, err)
	}
	if failure.Kind != kind {
		t.Errorf("got %q, expected %q", failure.Kind, kind)
	}
	if failure.Provider != "groq" {
		t.Errorf("the failure names provider %q", failure.Provider)
	}
	return failure
}

// received is a whole stream, put together the way an SDK does it.
type received struct {
	text, reasoning, finish string
	tools                   []chat.CalledFunction
	usage                   chat.Usage
}

// readAll reads to the end and checks the promises of the interface Stream on the way.
func readAll(t *testing.T, stream Stream) (received, error) {
	t.Helper()
	defer stream.Close()
	var all received
	for {
		chunk, err := stream.Next()
		if err != nil {
			return all, err
		}
		if chunk.ID == "" || chunk.Model == "" || chunk.Created == 0 {
			t.Errorf("a piece without id, model or time: %+v", chunk)
		}
		if chunk.Usage != nil {
			if len(chunk.Choices) != 0 {
				t.Error("the piece with the token count has choices")
			}
			all.usage = *chunk.Usage
			if _, err := stream.Next(); err != io.EOF {
				t.Errorf("after the token count came %v", err)
			}
			_, err := stream.Next() // and it stays finished
			return all, err
		}
		if len(chunk.Choices) == 0 {
			t.Error("a piece that says nothing")
		}
		for _, choice := range chunk.Choices {
			all.add(t, choice)
		}
	}
}

func (all *received) add(t *testing.T, choice chat.ChunkChoice) {
	t.Helper()
	if choice.Delta.Content != nil {
		all.text += *choice.Delta.Content
	}
	all.reasoning += choice.Delta.Reasoning
	for _, call := range choice.Delta.ToolCalls {
		if call.Index == nil {
			t.Fatal("a tool call without a number")
		}
		if *call.Index == len(all.tools) {
			all.tools = append(all.tools, chat.CalledFunction{})
		}
		all.tools[*call.Index].Name += call.Function.Name
		all.tools[*call.Index].Arguments += call.Function.Arguments
	}
	if choice.FinishReason != nil {
		if all.finish != "" {
			t.Error("the answer ended twice")
		}
		all.finish = *choice.FinishReason
	}
}
