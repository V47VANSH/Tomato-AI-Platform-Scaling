package pipeline

import (
	"encoding/json/jsontext"
	"encoding/json/v2"
	"math/rand/v2"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/resilience"
)

// choice is a model that may be asked, with what the route says about it.
type choice struct {
	model *config.Model
	rules config.Rules
}

func (choice choice) patience() resilience.Patience {
	return resilience.Patience{Tries: choice.rules.Tries, GoOnAfter: choice.rules.GoOnAfter}
}

func (choice choice) pause() time.Duration {
	if choice.rules.Pause > 0 {
		return choice.rules.Pause
	}
	return resilience.PauseBeforeRetry(rand.Float64())
}

// request returns what this model is asked. The caller's own request stays as it is, for the next model.
func (choice choice) request(request chat.Request) chat.Request {
	request.Model = choice.model.UpstreamName
	request.Headers, request.FirstWord = choice.rules.Headers, choice.rules.FirstWord

	settings := choice.rules.Settings
	if settings.Temperature != nil {
		request.Temperature = settings.Temperature
	}
	if settings.MaxTokens != nil {
		// The same limit has two names. We keep the one that the caller knows to work with this model.
		if request.MaxCompletionTokens != nil {
			request.MaxCompletionTokens = settings.MaxTokens
		} else {
			request.MaxTokens = settings.MaxTokens
		}
	}
	if len(settings.Others) > 0 {
		request.Unknown = overwrite(request.Unknown, settings.Others)
	}
	if request.Original != nil && settings.MaxTokens != nil {
		// Settings are in OpenAI's format. This is the one that Anthropic's format has under the same name.
		original := *request.Original
		original.Body = overwrite(original.Body, map[string]jsontext.Value{"max_tokens": asJSON(*settings.MaxTokens)})
		request.Original = &original
	}
	return request
}

// overwrite puts fields into a JSON object, in place of those with the same name.
func overwrite(object jsontext.Value, settings map[string]jsontext.Value) jsontext.Value {
	fields := map[string]jsontext.Value{}
	if len(object) > 0 {
		if err := json.Unmarshal(object, &fields); err != nil {
			return object // it was read before, so this cannot happen
		}
	}
	for name, value := range settings {
		fields[name] = value
	}
	return asJSON(fields)
}

func asJSON(value any) jsontext.Value {
	text, err := json.Marshal(value, json.Deterministic(true)) // the fields sorted, so that a provider's cache knows them again
	if err != nil {
		panic(err) // numbers, and JSON that was read before, can always be written
	}
	return text
}
