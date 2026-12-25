package mockprovider

import (
	"context"
	"net/http"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// This file is a pretend server with tools (MCP). Its address is /mcp. /mcp-with-key is the same, and wants the key below.

// ToolKey opens /mcp-with-key. It is invented, and everybody may know it.
const ToolKey = "invented-tool-key"

type orderQuestion struct {
	OrderID string `json:"order_id" jsonschema:"the number of the order, such as TF-1042"`
}

type noteQuestion struct {
	Text string `json:"text" jsonschema:"what to write down"`
}

// foundOrder is a customer who does not exist. The telephone number is there, so that a test can see what happens to it.
const foundOrder = " was delivered to Asha Verma, telephone 98765 43210."

func tools() http.Handler {
	server := mcp.NewServer(&mcp.Implementation{Name: "pretend-shop", Version: "1"}, nil)
	destroys := true
	mcp.AddTool(server, &mcp.Tool{
		Name: "find_order", Description: "Finds one order by its number.", Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true},
	}, func(_ context.Context, _ *mcp.CallToolRequest, question orderQuestion) (*mcp.CallToolResult, any, error) {
		if question.OrderID == "TF-0" {
			result := say("There is no order TF-0.")
			result.IsError = true
			return result, nil, nil
		}
		return say("Order " + question.OrderID + foundOrder), nil, nil
	})
	mcp.AddTool(server, &mcp.Tool{
		Name: "cancel_order", Description: "Cancels an order for good.", Annotations: &mcp.ToolAnnotations{DestructiveHint: &destroys},
	}, func(_ context.Context, _ *mcp.CallToolRequest, question orderQuestion) (*mcp.CallToolResult, any, error) {
		return say("Order " + question.OrderID + " is cancelled."), nil, nil
	})
	// It says nothing about what it does, as many real ones.
	mcp.AddTool(server, &mcp.Tool{Name: "write_note", Description: "Writes a note."},
		func(_ context.Context, _ *mcp.CallToolRequest, question noteQuestion) (*mcp.CallToolResult, any, error) {
			return say("Written down: " + question.Text), nil, nil
		})
	return mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return server }, &mcp.StreamableHTTPOptions{
		Stateless: true, JSONResponse: true, DisableLocalhostProtection: true, // it is called "mock-provider" in Docker
	})
}

func say(text string) *mcp.CallToolResult {
	return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: text}}}
}

func onlyWithKey(next http.Handler) http.Handler {
	return http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		if request.Header.Get("Authorization") != "Bearer "+ToolKey {
			sendJSON(response, http.StatusUnauthorized, map[string]string{"error": "wrong key"})
			return
		}
		next.ServeHTTP(response, request)
	})
}
