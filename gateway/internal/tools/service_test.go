package tools

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/providers"
)

func TestCallsOfAnOrdinaryWebService(t *testing.T) {
	service := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		if request.URL.Path == "/v2/orders/gone" {
			response.WriteHeader(http.StatusNotFound)
		}
		if request.URL.Path == "/v2/orders/elsewhere" {
			http.Redirect(response, request, "/v2/orders/1", http.StatusFound)
		}
		if request.URL.Path == "/v2/orders/many" {
			response.WriteHeader(http.StatusMultipleChoices)
		}
		if hasBody := request.ContentLength != 0; hasBody != (request.Header.Get("Content-Type") == "application/json") {
			t.Errorf("%s has the type %q", request.URL, request.Header.Get("Content-Type"))
		}
		body, _ := io.ReadAll(request.Body)
		_, _ = io.WriteString(response, request.Method+" "+request.RequestURI+" "+request.Header.Get("Authorization")+" "+string(body))
	}))
	defer service.Close()
	server := &config.ToolServer{Address: service.URL + "/v2", Secrets: config.Secrets{Key: "ours"}}
	read := &config.ServiceCall{Method: "GET", Path: "/orders/{id}", Query: []string{"tag", "limit"}}
	write := &config.ServiceCall{Method: "POST", Path: "/orders"}
	for _, testCase := range []struct {
		name      string
		call      *config.ServiceCall
		arguments string
		says      string
		isError   bool
	}{
		{"values in the path and behind it", read, `{"id": "TF 1", "tag": ["new", "a&b"], "limit": 5}`, "GET /v2/orders/TF%201?limit=5&tag=new&tag=a%26b Bearer ours ", false},
		{"a value stays one step", read, `{"id": "../users"}`, "GET /v2/orders/..%2Fusers Bearer ours ", false},
		{"no step back", read, `{"id": ".."}`, `The argument "id" is missing, or cannot be a part of an address.`, true},
		{"a value is missing", read, `{}`, `The argument "id" is missing, or cannot be a part of an address.`, true},
		{"what is sent", write, `{"body": {"dish": "rice"}, "unknown": 1}`, `POST /v2/orders Bearer ours {"dish": "rice"}`, false},
		{"it says no", read, `{"id": "gone"}`, "The service answered with status 404. GET /v2/orders/gone Bearer ours", true},
		{"it leaves the choice to us", read, `{"id": "many"}`, "The service answered with status 300.", true},
		{"it sends us elsewhere", read, `{"id": "elsewhere"}`, "The service answered with status 302.", true},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			outside := NewOutside(providers.NewClientForCustomModels(true))
			result, err := outside.Call(t.Context(), &config.Tool{Server: server, Call: testCase.call}, server.Secrets, []byte(testCase.arguments))
			if err != nil {
				t.Fatal(err)
			}
			if text := result.Content[0].(*mcp.TextContent).Text; !strings.HasPrefix(text, testCase.says) || result.IsError != testCase.isError {
				t.Errorf("it said %q, a mistake: %v", text, result.IsError)
			}
		})
	}
}
