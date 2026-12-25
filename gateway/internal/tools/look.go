package tools

import (
	"crypto/subtle"
	"encoding/json/v2"
	"errors"
	"log/slog"
	"net/http"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
)

// This file is for the control plane: it asks what a server can do, because only a gateway opens keys and connects to addresses
// that people type in.

type lookQuestion struct {
	URL              string  `json:"url"`
	CredentialSealed *string `json:"credential_sealed"`
	HeadersSealed    *string `json:"headers_sealed"`
}

type lookAnswer struct {
	Problem string      `json:"problem"` // for people. Empty: the server answered
	Tools   []foundTool `json:"tools"`
}

type foundTool struct {
	Name        string            `json:"name"`
	Description string            `json:"description"`
	InputSchema any               `json:"input_schema"`
	Effect      config.ToolEffect `json:"effect"` // as the server claims
}

const largestQuestion = 64 << 10 // 64 KB, for an address and two sealed texts

// look serves POST /internal/look. It proves itself with the token that also opens the settings for us.
func (server *Server) look(response http.ResponseWriter, request *http.Request) {
	if subtle.ConstantTimeCompare([]byte(request.Header.Get("Authorization")), []byte("Bearer "+server.parts.Token)) != 1 {
		sendJSON(response, http.StatusUnauthorized, map[string]string{"error": "this address is for the control plane"})
		return
	}
	var question lookQuestion
	if err := json.UnmarshalRead(http.MaxBytesReader(response, request.Body, largestQuestion), &question); err != nil {
		sendJSON(response, http.StatusBadRequest, map[string]string{"error": "the question cannot be read"})
		return
	}
	secrets, err := server.parts.Credentials.Open(question.CredentialSealed, question.HeadersSealed, question.URL)
	if err != nil {
		slog.Error("the key of a tool server cannot be opened", "error", err)
		sendJSON(response, http.StatusOK, lookAnswer{Problem: "Its key cannot be opened any more. Please enter it again.", Tools: []foundTool{}})
		return
	}
	found, err := server.outside.ListTools(request.Context(), question.URL, secrets)
	if err != nil {
		slog.Warn("a tool server could not be looked at", "error", err)
		sendJSON(response, http.StatusOK, lookAnswer{Problem: explainLook(err), Tools: []foundTool{}})
		return
	}
	answer := lookAnswer{Tools: []foundTool{}}
	for _, tool := range found {
		answer.Tools = append(answer.Tools, foundTool{
			Name: tool.Name, Description: tool.Description, InputSchema: withoutHeaderHints(tool.InputSchema), Effect: claimedEffect(tool.Annotations),
		})
	}
	sendJSON(response, http.StatusOK, answer)
}

func explainLook(err error) string {
	switch {
	case errors.Is(err, errTooLarge):
		return "Its answer is too large."
	case errors.Is(err, errKeyRefused):
		return "It refuses our key. Please check what it needs."
	}
	return "It does not answer as a tool server (MCP). Please check the address and the key."
}

// claimedEffect reads the hints of the protocol. A server without hints says nothing, and then nobody knows.
func claimedEffect(hints *mcp.ToolAnnotations) config.ToolEffect {
	switch {
	case hints == nil:
		return config.UnknownEffect
	case hints.ReadOnlyHint:
		return config.Reads
	case hints.DestructiveHint != nil && !*hints.DestructiveHint:
		return config.Writes
	}
	return config.Destroys // what the protocol says if there is no hint about it
}

// withoutHeaderHints takes "x-mcp-header" out of a schema. With it, callers would send some arguments to us a second time, in
// headers, where no policy looks. Our library adds those headers by itself when the server wants them.
func withoutHeaderHints(schema any) any {
	switch value := schema.(type) {
	case map[string]any:
		clean := make(map[string]any, len(value))
		for name, part := range value {
			if name != "x-mcp-header" {
				clean[name] = withoutHeaderHints(part)
			}
		}
		return clean
	case []any:
		clean := make([]any, len(value))
		for position, part := range value {
			clean[position] = withoutHeaderHints(part)
		}
		return clean
	}
	return schema
}
