package pipeline

import (
	"context"
	"log/slog"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// CountTokens asks the model that would answer first how many tokens a question has. Nothing is answered and nothing is
// paid, so there is no bill and no trace. The guardrails and the access list count all the same: the text leaves Tomato.
//
// Better no number than a guess, if we cannot ask: Claude Code then makes its own.
func (pipeline *Pipeline) CountTokens(ctx context.Context, question Question) (int, *chat.Error) {
	question.DataLevel = pipeline.levelOf(ctx, question)
	request, _, problem := inspect(question.Request, question.Caller.Key.Team)
	if problem != nil {
		return 0, problem
	}
	question.Request = request.request
	var answer Answer // stays empty. The policies write into it what they find
	choices, problem := pipeline.choose(ctx, question, &answer.story)
	if problem != nil {
		return 0, problem
	}
	if problem := pipeline.applyPolicies(&question, &request, choices, &answer); problem != nil {
		return 0, problem
	}
	if answer.guard.asksOutsideAboutQuestion() {
		return 0, cannotCount("A policy of your team asks somebody else about each question, and that has a price. So nothing is counted.")
	}
	counter, canCount := choices[0].model.Provider.(providers.TokenCounter)
	if !canCount {
		return 0, cannotCount("The provider of this model cannot count tokens.")
	}
	tokens, err := counter.CountTokens(ctx, choices[0].request(question.Request))
	if err == nil {
		return tokens, nil
	}
	failure := asFailure(err)
	if failure.Kind == providers.CallersMistake || failure.Kind == providers.CallerLeft {
		return 0, explain(failure)
	}
	slog.Warn("tokens could not be counted", "request_id", question.ID, "error", failure)
	return 0, chat.Unavailable("The tokens cannot be counted at the moment.", comeBackSoon)
}

func cannotCount(why string) *chat.Error {
	return &chat.Error{Status: http.StatusNotFound, Code: chat.CodeInvalidRequest, Message: why}
}
