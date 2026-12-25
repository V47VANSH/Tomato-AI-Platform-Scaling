package tools

import (
	"context"
	stdjson "encoding/json" // what the library of the protocol expects
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"io"
	"net/http"
	"sync/atomic"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
)

const (
	longestLook   = 20 * time.Second
	longestCall   = 60 * time.Second
	largestAnswer = 8 << 20 // 8 MB, of everything that a server says during one call
	mostTools     = 1000    // that we read. The control plane takes fewer
)

var (
	errTooLarge   = errors.New("the tool server said more than 8 MB")
	errKeyRefused = errors.New("the tool server refused our key")
)

// ourselves is how we introduce ourselves to a tool server.
var ourselves = &mcp.Implementation{Name: "tomato-ai-gateway", Version: "1"}

// Outside connects to tool servers with the official library of the protocol.
//
// Each call has a connection of its own, in the sense of the protocol. A server may remember things about a connection, and
// two people must never share those.
type Outside struct {
	client *http.Client
}

// NewOutside gets a client that only connects where we may go: the addresses were typed in by people.
func NewOutside(client *http.Client) *Outside {
	return &Outside{client: client}
}

// ListTools asks a server what it can do.
func (outside *Outside) ListTools(ctx context.Context, address string, secrets config.Secrets) ([]*mcp.Tool, error) {
	ctx, cancel := context.WithTimeout(ctx, longestLook)
	defer cancel()
	session, carrier, err := outside.connect(ctx, address, secrets)
	if err != nil {
		return nil, err
	}
	defer session.Close()

	var found []*mcp.Tool
	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			return nil, carrier.explain(err)
		}
		if found = append(found, tool); len(found) == mostTools {
			break
		}
	}
	return found, nil
}

// Call uses one tool once. It never tries again: nobody knows whether a call that failed did something all the same.
func (outside *Outside) Call(ctx context.Context, tool *config.Tool, secrets config.Secrets, arguments jsontext.Value) (*mcp.CallToolResult, error) {
	ctx, cancel := context.WithTimeout(ctx, longestCall)
	defer cancel()
	if tool.Call != nil {
		return outside.callService(ctx, tool, secrets, arguments)
	}
	session, carrier, err := outside.connect(ctx, tool.Server.Address, secrets)
	if err != nil {
		return nil, err
	}
	defer session.Close()
	result, err := session.CallTool(ctx, &mcp.CallToolParams{Name: tool.Name, Arguments: stdjson.RawMessage(arguments)})
	if err != nil {
		return nil, carrier.explain(err)
	}
	return result, nil
}

func (outside *Outside) connect(ctx context.Context, address string, secrets config.Secrets) (*mcp.ClientSession, *carrier, error) {
	client, carrier := outside.clientFor(secrets)
	// No capabilities: a server cannot ask our models something, or look into folders.
	session, err := mcp.NewClient(ourselves, &mcp.ClientOptions{Capabilities: &mcp.ClientCapabilities{}}).Connect(ctx, &mcp.StreamableClientTransport{
		Endpoint: address, HTTPClient: client, DisableStandaloneSSE: true, MaxRetries: -1,
	}, nil)
	if err != nil {
		return nil, nil, carrier.explain(fmt.Errorf("no connection to the tool server: %w", err))
	}
	return session, carrier, nil
}

func (outside *Outside) clientFor(secrets config.Secrets) (*http.Client, *carrier) {
	carrier := &carrier{next: outside.client.Transport, secrets: secrets}
	carrier.room.Store(largestAnswer)
	client := *outside.client
	client.Transport = carrier
	return &client, carrier
}

// carrier adds the company's key to each request, and stops an answer without an end.
type carrier struct {
	next    http.RoundTripper
	secrets config.Secrets
	room    atomic.Int64 // bytes that the server may still say

	isRefused atomic.Bool // it answered that our key is wrong
}

// explain says more about an error, if we saw the reason. The library only passes on that something went wrong.
func (carrier *carrier) explain(err error) error {
	switch {
	case carrier.isRefused.Load():
		return errors.Join(errKeyRefused, err)
	case carrier.room.Load() <= 0:
		return errors.Join(errTooLarge, err)
	}
	return err
}

func (carrier *carrier) RoundTrip(request *http.Request) (*http.Response, error) {
	request = request.Clone(request.Context()) // a RoundTripper may not change what it gets
	for name, value := range carrier.secrets.Headers {
		request.Header.Set(name, value)
	}
	if carrier.secrets.Key != "" {
		request.Header.Set("Authorization", "Bearer "+carrier.secrets.Key)
	}
	response, err := carrier.next.RoundTrip(request)
	if err != nil {
		return nil, err
	}
	if response.StatusCode == http.StatusUnauthorized || response.StatusCode == http.StatusForbidden {
		carrier.isRefused.Store(true)
	}
	response.Body = &limitedBody{ReadCloser: response.Body, room: &carrier.room}
	return response, nil
}

type limitedBody struct {
	io.ReadCloser
	room *atomic.Int64
}

func (body *limitedBody) Read(into []byte) (int, error) {
	if body.room.Load() <= 0 {
		return 0, errTooLarge
	}
	count, err := body.ReadCloser.Read(into)
	body.room.Add(-int64(count))
	return count, err
}
