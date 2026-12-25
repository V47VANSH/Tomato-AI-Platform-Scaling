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
func (pipeline *Pipeline) CountTokens(ctx context.Context, question Question) (int, *chat.Error) {
	request, _, problem := inspect(question.Request, question.Caller.Key.Team)
	if problem != nil {
		return 0, problem
	}
	question.Request = request.request
	models, problem := pipeline.choose(question, &story{})
	if problem != nil {
		return 0, problem
	}
	counter, canCount := models[0].Provider.(providers.TokenCounter)
	if !canCount {
		// Better no number than a guess: Claude Code then makes its own.
		return 0, &chat.Error{Status: http.StatusNotFound, Code: chat.CodeInvalidRequest, Message: "The provider of this model cannot count tokens."}
	}
	question.Request.Model = models[0].UpstreamName
	tokens, err := counter.CountTokens(ctx, question.Request)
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
