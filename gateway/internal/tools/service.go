package tools

import (
	"bytes"
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"unicode/utf8"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
)

// This file calls a tool that is an address of an ordinary web service (docs/decisions/0054). Everybody else sees a tool like
// every other.

// callService makes a request from the arguments. What the service refuses is a result too, because the model can read why.
func (outside *Outside) callService(ctx context.Context, tool *config.Tool, secrets config.Secrets, arguments jsontext.Value) (*mcp.CallToolResult, error) {
	request, mistake := prepareCall(ctx, tool, arguments)
	if mistake != "" {
		return sayMistake(mistake), nil
	}
	client, carrier := outside.clientFor(secrets)
	response, err := client.Do(request)
	if err != nil {
		return nil, carrier.explain(err)
	}
	defer response.Body.Close()
	body, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, carrier.explain(err)
	}
	text := string(body)
	if !utf8.Valid(body) {
		text = fmt.Sprintf("(%d bytes of %s)", len(body), response.Header.Get("Content-Type"))
	}
	if response.StatusCode >= http.StatusMultipleChoices { // also when it sends us elsewhere: we never follow
		return sayMistake(strings.TrimSpace(fmt.Sprintf("The service answered with status %d. %s", response.StatusCode, text))), nil
	}
	return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: text}}}, nil
}

func sayMistake(text string) *mcp.CallToolResult {
	return &mcp.CallToolResult{IsError: true, Content: []mcp.Content{&mcp.TextContent{Text: text}}}
}

// prepareCall puts every argument in its place. mistake is for the model, which can then try again with other values.
func prepareCall(ctx context.Context, tool *config.Tool, arguments jsontext.Value) (request *http.Request, mistake string) {
	var values map[string]jsontext.Value
	if err := json.Unmarshal(arguments, &values); err != nil {
		return nil, "The arguments are no JSON object."
	}
	path, mistake := fillPath(tool.Call.Path, values)
	if mistake != "" {
		return nil, mistake
	}
	address := tool.Server.Address + path
	if query := queryOf(tool.Call.Query, values); query != "" {
		address += "?" + query
	}
	var body io.Reader
	if content, isThere := values["body"]; isThere {
		body = bytes.NewReader(content)
	}
	request, err := http.NewRequestWithContext(ctx, tool.Call.Method, address, body)
	if err != nil {
		return nil, "These values make no address."
	}
	if body != nil {
		request.Header.Set("Content-Type", "application/json")
	}
	request.Header.Set("Accept", "application/json, text/*;q=0.9, */*;q=0.1")
	request.Header.Set("User-Agent", "llm-gateway/1.0")
	return request, ""
}

// fillPath turns "/orders/{order_id}" into "/orders/TF-1". A value stays one step of the path: with "../users" somebody could
// otherwise reach an address that nobody has approved.
func fillPath(template string, values map[string]jsontext.Value) (path, mistake string) {
	var filled strings.Builder
	for template != "" {
		before, rest, hasPlace := strings.Cut(template, "{")
		filled.WriteString(before)
		if !hasPlace {
			break
		}
		name, after, _ := strings.Cut(rest, "}")
		value := asText(values[name])
		if value == "" || value == "." || value == ".." {
			return "", fmt.Sprintf("The argument %q is missing, or cannot be a part of an address.", name)
		}
		filled.WriteString(url.PathEscape(value)) // also turns "/" into "%2F"
		template = after
	}
	return filled.String(), ""
}

func queryOf(names []string, values map[string]jsontext.Value) string {
	query := url.Values{}
	for _, name := range names {
		value, isThere := values[name]
		if !isThere || value.Kind() == 'n' { // null
			continue
		}
		var list []jsontext.Value
		if value.Kind() != '[' || json.Unmarshal(value, &list) != nil {
			list = []jsontext.Value{value}
		}
		for _, one := range list { // "?tag=new&tag=hot", as most services expect it
			query.Add(name, asText(one))
		}
	}
	return query.Encode()
}

// asText returns a text without its quotes, and everything else as it is written in JSON.
func asText(value jsontext.Value) string {
	var text string
	if value.Kind() == '"' && json.Unmarshal(value, &text) == nil {
		return text
	}
	return string(value)
}
