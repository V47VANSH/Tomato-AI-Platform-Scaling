package pipeline

import (
	"cmp"
	"encoding/json/jsontext"
	"maps"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
	"tomato-ai-platform/gateway/internal/routing"
)

// story is what an answer remembers about its question, for the trace.
type story struct {
	question   Question           // its request has no personal data
	hidden     *guardrails.Hidden // nil: the request could not be read
	wantStream bool
	route      string
	strategy   string
	keptBy     *config.Route   // the route that chose, if the conversation should stay with its model. nil: none
	stream     *watchedStream  // knows how a streamed answer ended
	forCache   *cache.Question // where the answer belongs in the cache. nil: it must not be kept
	cached     *cache.Answer   // that came from there. nil: none did

	// How the models were chosen. Only an explanation reads this (explain.go).
	through    *config.Route             // nil: no route was looked at
	considered []config.Target           // all models of the route that the team may get
	leftOut    map[string]routing.Reason // which of them would not be asked. nil: none
	keptModel  string                    // the one that this conversation had before
}

func (story *story) leaveOut(model string, reason routing.Reason) {
	if story.leftOut == nil {
		story.leftOut = map[string]routing.Reason{}
	}
	story.leftOut[model] = reason
}

// direct is the strategy of a request that names its model.
const direct = "direct"

// How a trace names the result of an attempt.
var outcomes = map[string]string{
	Answered:                       "success",
	Skipped:                        "skipped_open_breaker",
	OverLimit:                      "over_limit",
	string(providers.Unreachable):  "connection_error",
	string(providers.TooSlow):      "timeout",
	string(providers.TimedOut):     "timeout",
	string(providers.RateLimited):  "rate_limited",
	string(providers.BrokenAnswer): "stream_broken",
	string(providers.CallerLeft):   "caller_left",
	// ServerError, OurMistake, CallersMistake and Chaos: "http_error"
}

// Cost is what the team pays for the answer, in micro-rupees. Of a stream it is only known after the last byte.
func (answer *Answer) Cost() int64 {
	if answer.bill == nil || len(answer.bill.calls) == 0 {
		return 0 // from the cache, or nobody was asked
	}
	usage, _ := answer.bill.total()
	return amountOf(answer.bill.calls[0].model, usage).MicroRupees
}

// Trace describes what happened. Call it after the last byte has left. The times and the status are missing, because only
// internal/api knows them.
func (answer *Answer) Trace() records.Trace {
	story, key := answer.story, answer.story.question.Caller.Key
	findings := append(answer.Findings.describe(), answer.guard.describe()...) // first, because hide counts too, and these are what the question had
	trace := records.Trace{
		Format: records.TraceFormat, RequestID: story.question.ID,
		TeamID: key.Team.ID, KeyID: key.ID, ActorKind: key.OwnerKind, ActorID: key.ActorID,
		Application: key.Application, Environment: key.Environment, Kind: "live",
		Route: story.route, Strategy: story.strategy, RequestedModel: story.hide(story.question.Request.Model),
		IsStream: story.wantStream, CacheResult: string(cmp.Or(answer.CacheResult, cache.NotAsked)),
		FallbackCount: answer.Fallbacks, Attempts: answer.describeAttempts(), Guardrails: findings,
		Request: jsontext.Value("{}"), StartedAt: story.question.ArrivedAt.UTC(),
		DataLevel: string(story.question.DataLevel), Labels: map[string]string{},
	}
	if story.question.Caller.IsEvaluation {
		trace.Kind = "eval"
	}
	if key.KeepsTexts {
		trace.Request = describeQuestion(story.question.Request)
	}
	if key.OwnerKind == config.OwnedByAgent {
		trace.AgentID = &key.ActorID
		if person := key.Person(); person != "" {
			trace.OnBehalfOf = &person
		}
	}
	for name, value := range story.question.Labels {
		trace.Labels[name] = story.hide(value)
	}
	if version := story.question.PromptVersion; version != "" {
		trace.PromptVersionID = &version
	}
	if story.question.Session != "" {
		session := story.hide(story.question.Session)
		trace.SessionID = &session
	}
	if answer.Model != nil {
		trace.ServedModel, trace.ServedProvider = &answer.Model.Name, &answer.Model.Facts.Provider
	}
	if answer.bill != nil && len(answer.bill.calls) > 0 {
		usage, _ := answer.bill.total()
		trace.InputTokens, trace.OutputTokens = usage.PromptTokens, usage.CompletionTokens
		trace.Cost = answer.Cost()
		if key.KeepsTexts {
			trace.Response = answer.bill.calls[len(answer.bill.calls)-1].said.describe(story.hide)
		}
	}
	if story.cached != nil {
		var said said
		said.write(&said.text, story.cached.Text)
		trace.Response = said.describe(story.hide) // only teams that keep texts have a cache
	}
	return trace
}

// hide replaces the personal data and the secrets of a text that was not part of the messages.
func (story *story) hide(text string) string {
	if story.hidden == nil {
		return ""
	}
	return story.hidden.HideText(guardrails.HideSecrets(text))
}

func (answer *Answer) describeAttempts() []records.Attempt {
	described := []records.Attempt{}
	for position, attempt := range answer.Attempts {
		if stream := answer.story.stream; stream != nil && position == len(answer.Attempts)-1 {
			// It was "answered" when the first word came. Now we know the end.
			attempt.Took += stream.took
			if stream.failure != nil {
				attempt.Result = string(stream.failure.Kind)
			}
		}
		outcome, isSpecial := outcomes[attempt.Result]
		if !isSpecial {
			outcome = "http_error"
		}
		line := records.Attempt{
			Number: position + 1, Provider: attempt.Provider, Model: attempt.Model, Outcome: outcome, Breaker: attempt.Breaker,
			IsChaos: attempt.Result == string(providers.Chaos), LatencyMs: attempt.Took.Milliseconds(),
		}
		if attempt.Status != 0 {
			line.StatusCode = &attempt.Status
		}
		described = append(described, line)
	}
	return described
}

func (findings Findings) describe() []records.Finding {
	described := []records.Finding{}
	for _, kind := range slices.Sorted(maps.Keys(findings.PersonalData)) {
		described = append(described, records.Finding{Kind: strings.ToLower(string(kind)), Count: findings.PersonalData[kind]})
	}
	if findings.BlockedTopic != "" {
		described = append(described, records.Finding{Kind: "blocked_topic", Count: 1})
	}
	if findings.Repairs > 0 {
		described = append(described, records.Finding{Kind: "schema_repair", Count: findings.Repairs})
	}
	return described
}

// describe also works for a request that was refused before there was a guard.
func (guard *guard) describe() []records.Finding {
	if guard == nil {
		return nil
	}
	var described []records.Finding
	for _, finding := range guard.findings {
		described = append(described, records.Finding{
			Kind: string(finding.Check), Count: finding.Count, PolicyID: finding.Policy.ID, Policy: finding.Policy.Name,
			Place: string(finding.Place), Action: finding.Action,
		})
	}
	return described
}
