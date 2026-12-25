// Package prompts puts a saved prompt in front of a request that names one (docs/decisions/0065).
package prompts

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"regexp"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

const (
	usualLabel   = "production" // for a caller who names neither a label nor a version
	anyModel     = "auto"       // the caller leaves the choice to us, so the prompt may choose
	longestValue = 100_000      // letters of one variable
)

// variable finds "{{name}}" and "{{ name }}". The control plane has the same rule.
var variable = regexp.MustCompile(`\{\{\s*([A-Za-z][A-Za-z0-9_]{0,59})\s*\}\}`)

// Use changes a request that names a prompt: the messages of the prompt come first, and its settings count where the caller
// has said nothing. It returns the id of the version. A request without a prompt stays as it is, and the id is empty.
func Use(request *chat.Request, key *config.Key, now time.Time) (versionID string, problem *chat.Error) {
	if request.Tomato == nil || request.Tomato.Prompt == nil {
		return "", nil
	}
	wish := *request.Tomato.Prompt
	version, problem := find(wish, key.Access, now)
	if problem != nil {
		return "", problem
	}
	filled, problem := fillIn(version, wish.Variables)
	if problem != nil {
		return "", problem
	}
	request.Messages = append(filled, request.Messages...)
	useSettings(request, version)
	return version.ID, nil
}

func find(wish chat.PromptWish, access *config.Access, now time.Time) (*config.PromptVersion, *chat.Error) {
	permit, isKnown := access.FindPrompt(wish.Name)
	if !isKnown {
		return nil, chat.InvalidRequest("tomato.prompt.name", fmt.Sprintf("There is no prompt %q for your team.", wish.Name))
	}
	if !permit.IsValid(now) {
		return nil, chat.PermissionDenied(fmt.Sprintf("You may not use the prompt %q. Its page in the console says who can change that.", wish.Name))
	}
	if wish.Version != nil {
		version := permit.Prompt.Versions[*wish.Version]
		if version == nil {
			message := fmt.Sprintf("The prompt %q has no version %d, or it is an old one without a label.", wish.Name, *wish.Version)
			return nil, chat.InvalidRequest("tomato.prompt.version", message)
		}
		return version, nil
	}
	label := wish.Label
	if label == "" {
		label = usualLabel
	}
	version := permit.Prompt.Versions[permit.Prompt.Labels[label]]
	if version == nil {
		message := fmt.Sprintf("No version of the prompt %q has the label %q.", wish.Name, label)
		return nil, chat.InvalidRequest("tomato.prompt.label", message)
	}
	return version, nil
}

// fillIn returns the messages with the values of their variables. What a caller says too much is left out: a newer version may
// need less, and a release must not break the programs that use it.
func fillIn(version *config.PromptVersion, said map[string]string) ([]chat.Message, *chat.Error) {
	values := map[string]string{}
	for _, known := range version.Variables {
		value, isSaid := said[known.Name]
		if !isSaid && known.Usual == nil {
			message := fmt.Sprintf("Version %d of this prompt needs the variable %q.", version.Number, known.Name)
			return nil, chat.InvalidRequest("tomato.prompt.variables", message)
		}
		if !isSaid {
			value = *known.Usual
		}
		if len(value) > longestValue {
			return nil, chat.InvalidRequest("tomato.prompt.variables", fmt.Sprintf("The variable %q is too long.", known.Name))
		}
		values[known.Name] = value
	}

	messages := make([]chat.Message, 0, len(version.Messages))
	for _, message := range version.Messages {
		// One pass over the text: a "{{name}}" inside a value stays as it is, so nobody can reach another variable with it.
		text := variable.ReplaceAllStringFunc(message.Content, func(found string) string {
			return values[variable.FindStringSubmatch(found)[1]]
		})
		content, err := json.Marshal(text, jsontext.AllowInvalidUTF8(true))
		if err != nil {
			return nil, chat.InvalidRequest("tomato.prompt.variables", "A variable cannot be read.")
		}
		messages = append(messages, chat.Message{Role: message.Role, Content: content})
	}
	return messages, nil
}

func useSettings(request *chat.Request, version *config.PromptVersion) {
	if request.Model == anyModel && version.Model != "" {
		request.Model = version.Model
	}
	if request.Temperature == nil {
		request.Temperature = version.Temperature
	}
	if request.MaxTokens == nil && request.MaxCompletionTokens == nil {
		request.MaxTokens = version.MaxTokens
	}
	if request.ResponseFormat == nil && version.AnswerSchema != nil {
		wanted := `{"json_schema":{"name":"answer","schema":` + string(version.AnswerSchema) + `}}`
		request.ResponseFormat = &chat.ResponseFormat{Type: "json_schema", Unknown: jsontext.Value(wanted)}
	}
}
