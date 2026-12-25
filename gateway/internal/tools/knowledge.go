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

// A knowledge base looks like a server with one tool, "search" (docs/decisions/0057). So every program that can use tools can also
// use our documents, and all rules for tools hold for them. Behind it is no server, but our own agent runtime.

const longestSearch = 15 * time.Second

// Knowledge asks the agent runtime.
type Knowledge struct {
	Client  *http.Client // one that reaches our own services
	Address string
	Token   string // proves that we are a gateway
}

type searchQuestion struct {
	BaseID         string `json:"base_id"`
	TeamID         string `json:"team_id"`
	Application    string `json:"application"`
	Question       string `json:"question"`
	QuestionToKeep string `json:"question_to_keep"` // without personal data
}

// Search returns what the documents say about a question. arguments and clean are the same call, and clean has no personal data.
func (knowledge *Knowledge) Search(ctx context.Context, base *config.ToolServer, key *config.Key, arguments, clean jsontext.Value) (*mcp.CallToolResult, error) {
	var asked, toKeep struct {
		Question string `json:"question"`
	}
	if json.Unmarshal(arguments, &asked) != nil || json.Unmarshal(clean, &toKeep) != nil || asked.Question == "" {
		return sayMistake(`A search needs a "question", as a text.`), nil
	}
	body, err := json.Marshal(searchQuestion{base.ID, key.Team.ID, key.Application, asked.Question, toKeep.Question})
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithTimeout(ctx, longestSearch)
	defer cancel()
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, knowledge.Address+"/internal/knowledge/search", bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	request.Header.Set("Authorization", "Bearer "+knowledge.Token)
	request.Header.Set("Content-Type", "application/json")
	response, err := knowledge.Client.Do(request)
	if err != nil {
		return nil, fmt.Errorf("the agent runtime did not answer: %w", err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("the agent runtime answered with status %d", response.StatusCode)
	}
	var found struct {
		Text string `json:"text"`
	}
	if json.UnmarshalRead(io.LimitReader(response.Body, largestAnswer), &found) != nil {
		return nil, errors.New("the answer of the agent runtime cannot be read")
	}
	return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: found.Text}}}, nil
}
