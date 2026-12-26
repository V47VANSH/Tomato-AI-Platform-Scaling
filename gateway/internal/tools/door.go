package tools

import (
	"context"
	stdjson "encoding/json" // what the library of the protocol expects
	"encoding/json/jsontext"
	"encoding/json/v2"
	"time"
	"uuid"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
)

// openDoor makes what one caller sees at one address: only the tools that they may use, with our own words for them.
func (server *Server) openDoor(visit visit) *mcp.Server {
	door := mcp.NewServer(&mcp.Implementation{Name: visit.door.Name, Version: "1"}, &mcp.ServerOptions{
		Instructions: visit.door.Description, PageSize: len(visit.tools) + 1,
		Capabilities: &mcp.ServerCapabilities{Tools: &mcp.ToolCapabilities{}}, // also when this caller may use none of them
	})
	for _, tool := range visit.tools {
		door.AddTool(&mcp.Tool{
			Name: tool.Name, Description: tool.Description, InputSchema: stdjson.RawMessage(tool.InputSchema), Annotations: hintsFor(tool.Effect),
		}, func(ctx context.Context, request *mcp.CallToolRequest) (*mcp.CallToolResult, error) {
			return server.useTool(ctx, visit, tool, request.Params.Arguments), nil
		})
	}
	return door
}

// useTool sends one call through all steps. Also a refusal is a result: a model can only read those, and then do something else.
func (server *Server) useTool(ctx context.Context, visit visit, tool config.OfferedTool, arguments []byte) *mcp.CallToolResult {
	question := pipeline.ToolQuestion{
		ID: uuid.NewV7().String(), Caller: visit.caller, Door: visit.door.Name, Tool: tool, Arguments: arguments, ArrivedAt: time.Now(),
		Session: visit.session, Labels: visit.labels, DataLevel: visit.dataLevel,
	}
	if len(question.Arguments) == 0 {
		question.Arguments = []byte("{}")
	}
	var original *mcp.CallToolResult
	result, trace, problem := server.parts.Pipeline.UseTool(ctx, question, func(ctx context.Context, clean jsontext.Value) (pipeline.ToolResult, error) {
		answer, err := server.call(ctx, visit, tool.Tool, question.Arguments, clean)
		if err != nil {
			return pipeline.ToolResult{}, err
		}
		original = answer
		return pipeline.ToolResult{Texts: textsOf(answer), HasError: answer.IsError}, nil
	})
	server.parts.Traces.Add(trace)
	if problem != nil {
		return &mcp.CallToolResult{IsError: true, Meta: aboutCall(question, problem), Content: []mcp.Content{&mcp.TextContent{Text: problem.Message}}}
	}
	if original.NeedsInput() {
		text := "This tool asks a question back, and the gateway cannot pass it on. Please give it everything at once."
		return &mcp.CallToolResult{IsError: true, Content: []mcp.Content{&mcp.TextContent{Text: text}}}
	}
	answer := withTexts(original, result.Texts)
	answer.Meta = aboutCall(question, nil)
	return answer
}

// aboutCall is for programs. A model reads the text of a result, and programs that run agents read this.
func aboutCall(question pipeline.ToolQuestion, problem *chat.Error) mcp.Meta {
	about := mcp.Meta{"tomato/request_id": question.ID}
	if problem != nil {
		about["tomato/error_code"] = problem.Code
		if problem.WaitingCall != "" {
			about["tomato/waiting_call"] = problem.WaitingCall
		}
	}
	return about
}

// call asks the control plane, our own documents, or the server of the tool.
func (server *Server) call(ctx context.Context, visit visit, tool *config.Tool, arguments, clean jsontext.Value) (answer *mcp.CallToolResult, err error) {
	key := visit.caller.Key
	switch {
	case visit.door == ourDoor:
		return server.parts.Reports.Read(ctx, visit.reportKey, tool.Name, arguments)
	case tool.Server.IsKnowledge:
		return server.parts.Knowledge.Search(ctx, tool.Server, key, arguments, clean)
	}
	err = server.callAs(ctx, key, tool, func(secrets config.Secrets) (err error) {
		answer, err = server.outside.Call(ctx, tool, secrets, arguments)
		return err
	})
	return answer, err
}

// textsOf returns everything that a model could read in a result: its texts, the texts of files in it, and the structured
// content as JSON, which comes last.
func textsOf(result *mcp.CallToolResult) []string {
	var texts []string
	for _, content := range result.Content {
		switch content := content.(type) {
		case *mcp.TextContent:
			texts = append(texts, content.Text)
		case *mcp.EmbeddedResource:
			if content.Resource != nil {
				texts = append(texts, content.Resource.Text)
			}
		}
	}
	if result.StructuredContent != nil {
		structured, err := json.Marshal(result.StructuredContent)
		if err != nil {
			structured = []byte("null")
		}
		texts = append(texts, string(structured))
	}
	return texts
}

// withTexts puts the texts back, in the same order, after the policies have looked at them.
func withTexts(result *mcp.CallToolResult, texts []string) *mcp.CallToolResult {
	next := func() string {
		text := texts[0]
		texts = texts[1:]
		return text
	}
	clean := &mcp.CallToolResult{IsError: result.IsError, Content: []mcp.Content{}}
	for _, content := range result.Content {
		switch content := content.(type) {
		case *mcp.TextContent:
			clean.Content = append(clean.Content, &mcp.TextContent{Text: next(), Annotations: content.Annotations})
		case *mcp.EmbeddedResource:
			if content.Resource != nil {
				file := *content.Resource
				file.Text = next()
				clean.Content = append(clean.Content, &mcp.EmbeddedResource{Resource: &file, Annotations: content.Annotations})
			}
		default:
			clean.Content = append(clean.Content, content) // a picture, a sound or a link
		}
	}
	if result.StructuredContent != nil {
		if structured := stdjson.RawMessage(next()); stdjson.Valid(structured) {
			clean.StructuredContent = structured
		}
	}
	return clean
}

// hintsFor tells the caller's program what we know, and not what the server claims. Many programs ask their person before a
// call that destroys something.
func hintsFor(effect config.ToolEffect) *mcp.ToolAnnotations {
	destroys := effect == config.Destroys || effect == config.UnknownEffect
	return &mcp.ToolAnnotations{ReadOnlyHint: effect == config.Reads, DestructiveHint: &destroys}
}
