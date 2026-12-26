package tools

import (
	"bytes"
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/config"
)

// Our own server with tools (docs/decisions/0068). With it an assistant can answer "which team spent the most yesterday?". It
// opens only with a report key, and a report key opens nothing else. Behind it is no server, but the control plane.

const (
	ourOwnServer  = "tomato" // the control plane lets nobody else have this name
	longestReport = 20 * time.Second
)

// Reports asks the control plane for numbers.
type Reports struct {
	Client  *http.Client // one that reaches our own services
	Address string
	Token   string // proves that we are a gateway
}

type reportQuestion struct {
	Key       string         `json:"key"` // so that the control plane can see for itself whose it is, and what they may see
	Report    string         `json:"report"`
	Arguments jsontext.Value `json:"arguments"`
}

// Read returns one report, as a text for a model. A question that makes no sense is an answer too.
func (reports *Reports) Read(ctx context.Context, secret, report string, arguments jsontext.Value) (*mcp.CallToolResult, error) {
	body, err := json.Marshal(reportQuestion{secret, report, arguments})
	if err != nil {
		return sayMistake("The arguments have to be a JSON object."), nil
	}
	ctx, cancel := context.WithTimeout(ctx, longestReport)
	defer cancel()
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, reports.Address+"/internal/reports", bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+reports.Token)
	request.Header.Set("Content-Type", "application/json")
	response, err := reports.Client.Do(request)
	if err != nil {
		return nil, fmt.Errorf("the control plane did not answer: %w", err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("the control plane answered with status %d", response.StatusCode)
	}
	var answer struct {
		Text      string `json:"text"`
		IsMistake bool   `json:"is_mistake"`
	}
	if json.UnmarshalRead(io.LimitReader(response.Body, largestAnswer), &answer) != nil {
		return nil, errors.New("the report cannot be read")
	}
	return &mcp.CallToolResult{IsError: answer.IsMistake, Content: []mcp.Content{&mcp.TextContent{Text: answer.Text}}}, nil
}

// ourDoor is the same for everybody. What somebody may see decides the control plane.
var ourDoor = makeOurDoor()

func makeOurDoor() *config.ToolDoor {
	server := &config.ToolServer{ID: ourOwnServer, Name: ourOwnServer, DataLevel: config.Restricted}
	door := &config.ToolDoor{
		ID: ourOwnServer, Name: ourOwnServer,
		Description: "Numbers of the company's AI platform: what teams spend, use and wait for. It only reads.",
	}
	for _, one := range []struct{ name, description string }{
		{"spend_and_usage", "What was spent on AI models, in Indian rupees, with tokens and requests. " +
			`For example, which team spent the most yesterday: {"from": "yesterday", "by": "team"}`},
		{"delay_and_errors", "How long answers took, how many requests failed, and how often another provider had to help. " +
			`For example, the slowest models today: {"from": "today", "by": "model"}`},
	} {
		tool := &config.Tool{
			ID: ourOwnServer + "/" + one.name, Name: one.name, Server: server, Description: one.description,
			InputSchema: jsontext.Value(questionForm), Effect: config.Reads,
		}
		door.Tools = append(door.Tools, config.OfferedTool{Name: tool.Name, Tool: tool})
	}
	return door
}

// questionForm is what a model may write. platform_reports.py in the control plane reads it.
const questionForm = `{
  "type": "object",
  "properties": {
    "from": {"type": "string", "description": "The first day: 2026-01-31, \"today\" or \"yesterday\". Days are those of India. Without it: today"},
    "to": {"type": "string", "description": "The last day, which counts too. Without it: only the first day. At most 92 days"},
    "by": {"type": "string", "enum": ["team", "model", "day", "application", "agent", "person"], "description": "One line for each of these"},
    "team": {"type": "string", "description": "The name of one team. Without it: every team that this key may show"}
  },
  "additionalProperties": false
}`
