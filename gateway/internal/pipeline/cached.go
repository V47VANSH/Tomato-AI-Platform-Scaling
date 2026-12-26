package pipeline

import (
	"context"
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/cache"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// Cache has answers to questions that somebody in the same team has asked before. *cache.Cache does.
type Cache interface {
	Find(ctx context.Context, question *cache.Question, policy cache.Policy, models []string) (cache.Answer, cache.Result)
	Keep(question cache.Question, answer cache.Answer)
}

// readForCache says what the cache has to know about a request, or false if it must stay out of it. That is so for everything
// that is only for one person, that has an effect, or that nobody may keep.
func (pipeline *Pipeline) readForCache(question Question, request inspected, choices []choice, answer *Answer) (cache.Question, bool) {
	key, through := question.Caller.Key, answer.story.through
	isForAll := pipeline.cache != nil && key.Team.Cache != nil && key.KeepsTexts &&
		!question.SkipsCache && !question.isExtra() && question.FailingProvider == "" &&
		key.OwnerKind != config.OwnedByAgent && !question.Caller.IsEvaluation &&
		(through == nil || !through.IsPersonal) &&
		// Something was hidden: the question is about a person, or has a secret in it.
		request.hidden.IsEmpty() && answer.guard.removal.IsEmpty()
	if !isForAll {
		return cache.Question{}, false
	}
	text := string(write(question.Request.Messages))
	if guardrails.HideSecrets(text) != text {
		return cache.Question{}, false
	}

	setting := cache.Setting{DataLevel: string(question.DataLevel)}
	if through != nil {
		setting.Route = through.ID
	}
	for _, policy := range key.Team.Policies {
		setting.Policies = append(setting.Policies, policy.ID)
	}
	// With the settings of the route, because one of them can be a high temperature.
	asked := choices[0].request(question.Request)
	asked.Model = question.Request.Model
	return cache.ReadQuestion(key.Team.ID, asked, setting)
}

// findCached looks for an answer. It only takes one of a model that would be asked now: an answer of a model that this caller may not
// use, or that is not meant for data of this level, does not reach them through the cache either.
func (pipeline *Pipeline) findCached(ctx context.Context, question Question, request inspected, choices []choice, answer *Answer) bool {
	asked, isPossible := pipeline.readForCache(question, request, choices, answer)
	if !isPossible {
		return false
	}
	var models []string
	for _, choice := range choices {
		models = append(models, choice.model.Name)
	}
	found, result := pipeline.cache.Find(ctx, &asked, *question.Caller.Key.Team.Cache, models)
	answer.CacheResult = result
	position := slices.Index(models, found.Model)
	if result == cache.Missed || position == -1 {
		answer.CacheResult = cache.Missed
		answer.story.forCache = &asked
		return false
	}
	answer.Model = choices[position].model
	answer.Whole = completionOf(question.ID, found)
	answer.story.cached = &found
	answer.bill.isFree = true
	return true
}

func completionOf(requestID string, found cache.Answer) *chat.Completion {
	return &chat.Completion{
		ID: "chatcmpl-" + requestID, Object: "chat.completion", Created: time.Now().Unix(), Model: found.Model,
		Choices: []chat.Choice{{Message: chat.AnswerMessage{Role: "assistant", Content: &found.Text}, FinishReason: chat.FinishedSpeaking}},
		Usage:   chat.Usage{PromptTokens: found.InputTokens, CompletionTokens: found.OutputTokens, TotalTokens: found.InputTokens + found.OutputTokens},
	}
}

// keepForOthers gives a good answer to the cache, after the last word has left. An answer that broke off, was refused, calls a
// tool, is very long, or has personal data or a secret in it is not kept.
func (pipeline *Pipeline) keepForOthers(answer *Answer) {
	story := &answer.story
	if story.forCache == nil || answer.bill == nil || len(answer.bill.calls) == 0 || answer.Model == nil {
		return
	}
	if stream := story.stream; stream != nil && (!stream.hasEnded || stream.wasStopped || stream.failure != nil) {
		return
	}
	said := &answer.bill.calls[len(answer.bill.calls)-1].said
	text := said.text.String()
	if text == "" || said.isCut || said.calls.Len() > 0 || said.finish != chat.FinishedSpeaking || story.hide(text) != text {
		return
	}
	usage, _ := answer.bill.total()
	pipeline.cache.Keep(*story.forCache, cache.Answer{
		Text: text, Model: answer.Model.Name, InputTokens: usage.PromptTokens, OutputTokens: usage.CompletionTokens,
	})
}
