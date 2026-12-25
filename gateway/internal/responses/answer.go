package responses

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// fields is one JSON object. The format has many kinds of them, and we only ever write them, so shapes would not help.
type fields = map[string]any

// Answer writes the answer to one question, whole or event by event.
type Answer struct {
	ID    string // of the request, so that an answer can be found in the traces
	Model string // the name that the caller knows
	Asked Asked

	createdAt time.Time
	output    []fields // the items that are finished
	number    int      // of the next event
	open      openItem
	reason    string // why the answer ended. The event about it waits for the token count
}

// WriteWhole returns a whole answer.
func (answer *Answer) WriteWhole(whole chat.Completion) jsontext.Value {
	answer.createdAt = time.Now()
	if len(whole.Choices) > 0 {
		message := whole.Choices[0].Message
		answer.reason = whole.Choices[0].FinishReason
		if message.Reasoning != "" {
			answer.addItem(answer.newItem(reasoningItem), message.Reasoning)
		}
		if message.Content != nil && *message.Content != "" {
			answer.addItem(answer.newItem(messageItem), *message.Content)
		}
		for _, call := range message.ToolCalls {
			answer.addItem(answer.newCall(call), call.Function.Arguments)
		}
	}
	return write(answer.describe(answer.endStatus(), &whole.Usage))
}

func (answer *Answer) addItem(item openItem, text string) {
	item.text.WriteString(text)
	answer.output = append(answer.output, item.describe("completed"))
}

// describe returns the object around an answer. Most of it repeats the question.
func (answer *Answer) describe(status string, usage *chat.Usage) fields {
	asked := answer.Asked.question
	tools := []fields{}
	for _, tool := range answer.Asked.tools {
		tools = append(tools, describeTool(tool))
	}
	described := fields{
		"id": "resp_" + answer.ID, "object": "response", "created_at": answer.createdAt.Unix(), "status": status, "model": answer.Model,
		"output": answer.outputSoFar(), "error": nil, "incomplete_details": nil,
		"instructions": orNull(asked.Instructions), "max_output_tokens": asked.MaxTokens, "temperature": asked.Temperature, "top_p": asked.TopP,
		"parallel_tool_calls": asked.ParallelCalls == nil || *asked.ParallelCalls,
		"tools":               tools, "tool_choice": orElse(asked.ToolChoice, `"auto"`), "text": fields{"format": orElse(formatOf(asked), `{"type":"text"}`)},
		"store": false, "previous_response_id": nil, "truncation": "disabled", "metadata": fields{},
		"reasoning": fields{"effort": nil, "summary": nil}, "usage": nil,
	}
	if asked.Reasoning != nil {
		described["reasoning"] = fields{"effort": orNull(asked.Reasoning.Effort), "summary": nil}
	}
	if status == "incomplete" {
		described["incomplete_details"] = fields{"reason": whyIncomplete[answer.reason]}
	}
	if usage != nil {
		described["usage"] = writeUsage(*usage)
	}
	return described
}

func (answer *Answer) outputSoFar() []fields {
	if answer.output == nil {
		return []fields{} // a list, and not null
	}
	return answer.output
}

func describeTool(tool tool) fields {
	if tool.Type == customTool {
		return fields{"type": customTool, "name": tool.Name, "description": tool.Description}
	}
	strict := tool.Strict != nil && *tool.Strict
	return fields{"type": functionTool, "name": tool.Name, "description": tool.Description, "parameters": orElse(tool.Parameters, "null"), "strict": strict}
}

func formatOf(asked question) jsontext.Value {
	if asked.Text == nil {
		return nil
	}
	return asked.Text.Format
}

func orElse(value jsontext.Value, usual string) jsontext.Value {
	if len(value) == 0 {
		return jsontext.Value(usual)
	}
	return value
}

func orNull(text string) any {
	if text == "" {
		return nil
	}
	return text
}

// whyIncomplete has the reasons for which an answer counts as cut off, by their name in the older format.
var whyIncomplete = map[string]string{"length": "max_output_tokens", "content_filter": "content_filter"}

func (answer *Answer) endStatus() string {
	if whyIncomplete[answer.reason] != "" {
		return "incomplete"
	}
	return "completed"
}

func writeUsage(counted chat.Usage) fields {
	var details struct {
		Answer struct {
			Reasoning int `json:"reasoning_tokens"`
		} `json:"completion_tokens_details"`
	}
	if len(counted.Unknown) > 0 {
		_ = json.Unmarshal(counted.Unknown, &details) // most providers do not tell
	}
	return fields{
		"input_tokens": counted.PromptTokens, "input_tokens_details": counted.FromCache(),
		"output_tokens": counted.CompletionTokens, "output_tokens_details": fields{"reasoning_tokens": details.Answer.Reasoning},
		"total_tokens": counted.PromptTokens + counted.CompletionTokens,
	}
}

func (answer *Answer) newItem(kind string) openItem {
	prefix := map[string]string{messageItem: "msg", reasoningItem: "rs", callItem: "fc", customCallItem: "ctc"}[kind]
	return openItem{kind: kind, id: fmt.Sprintf("%s_%s_%d", prefix, answer.ID, len(answer.output))}
}

func (answer *Answer) newCall(call chat.ToolCall) openItem {
	kind := callItem
	if answer.Asked.customTools[call.Function.Name] {
		kind = customCallItem
	}
	item := answer.newItem(kind)
	item.callID, item.name = call.ID, call.Function.Name
	return item
}
