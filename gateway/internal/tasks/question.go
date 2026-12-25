// Package tasks reads the questions and answers of models that do not chat: embeddings, reranking and moderation
// (docs/decisions/0045).
//
// The gateway changes little in them. A question travels in chat.Request like every other, with all its fields unread in
// Unknown, so that guardrails, limits and routes need to know nothing about tasks.
package tasks

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"

	"tomato-ai-platform/gateway/internal/chat"
)

type fields = map[string]jsontext.Value

// textFields says where the texts of a question stand.
var textFields = map[chat.Task][]string{
	chat.Embedding:  {"input"},
	chat.Rerank:     {"query", "documents"},
	chat.Moderation: {"input"},
}

// ReadQuestion reads the body of a request.
func ReadQuestion(task chat.Task, body []byte) (chat.Request, *chat.Error) {
	var asked fields
	if err := json.Unmarshal(body, &asked); err != nil || asked == nil {
		return chat.Request{}, chat.InvalidRequest("", "The body is not a valid JSON object.")
	}
	request := chat.Request{Task: task}
	if json.Unmarshal(asked["model"], &request.Model) != nil || request.Model == "" {
		return chat.Request{}, chat.InvalidRequest("model", fmt.Sprintf(`"model" is missing. Send the name of a model or route of the kind %q.`, task))
	}
	for _, name := range textFields[task] {
		if problem := checkTexts(name, asked[name]); problem != nil {
			return chat.Request{}, problem
		}
	}
	if task == chat.Rerank {
		if limit, isSet := readLimit(asked); isSet && limit < 1 {
			return chat.Request{}, chat.InvalidRequest("top_n", `"top_n" must be a whole number of at least 1.`)
		}
	}
	for _, ours := range []string{"model", "stream", "tomato"} {
		delete(asked, ours)
	}
	request.Unknown = write(asked)
	return request, nil
}

func checkTexts(name string, value jsontext.Value) *chat.Error {
	switch value.Kind() {
	case '"':
		if name != "documents" && string(value) != `""` {
			return nil
		}
	case '[':
		if name == "query" {
			break
		}
		texts := listOf(value)
		for _, text := range texts {
			if kind := text.Kind(); kind != '"' && kind != '{' { // an object is a picture or a text with its title
				return chat.InvalidRequest(name, fmt.Sprintf("%q must hold texts. The gateway cannot look for personal data in the numbers of tokens, so it does not accept them.", name))
			}
		}
		if len(texts) > 0 {
			return nil
		}
	}
	return chat.InvalidRequest(name, fmt.Sprintf("%q is missing or empty.", name))
}

// readLimit returns how many results the caller wants of a reranking.
func readLimit(asked fields) (limit int, isSet bool) {
	value := asked["top_n"]
	if len(value) == 0 || value.Kind() == 'n' {
		return 0, false
	}
	if json.Unmarshal(value, &limit) != nil {
		return 0, true
	}
	return limit, true
}

// WriteQuestion returns the body for a provider.
func WriteQuestion(request chat.Request) jsontext.Value {
	asked := readFields(request.Unknown)
	asked["model"] = write(request.Model)
	// Providers have different names for it, and refuse the others'. So we cut off the answer ourselves.
	delete(asked, "top_n")
	return write(asked)
}

// Messages returns the texts of a question as a trace shows them.
func Messages(request chat.Request) []chat.Message {
	var messages []chat.Message
	asked := readFields(request.Unknown)
	for _, name := range textFields[request.Task] {
		for _, text := range textsOf(asked[name]) {
			if text.Kind() != '"' {
				text = write(string(text))
			}
			messages = append(messages, chat.Message{Role: "user", Content: text})
		}
	}
	return messages
}

func textsOf(value jsontext.Value) []jsontext.Value {
	if value.Kind() == '[' {
		return listOf(value)
	}
	return []jsontext.Value{value}
}

func listOf(value jsontext.Value) []jsontext.Value {
	var list []jsontext.Value
	_ = json.Unmarshal(value, &list) // what is no list is empty
	return list
}

func readFields(value jsontext.Value) fields {
	read := fields{}
	_ = json.Unmarshal(value, &read) // what is no object has no fields
	if read == nil {                 // null
		return fields{}
	}
	return read
}

// write can only fail for letters that are not UTF-8, and those are replaced.
func write(value any) jsontext.Value {
	text, _ := json.Marshal(value, jsontext.AllowInvalidUTF8(true), json.Deterministic(true))
	return text
}
