package providers

import (
	"context"
	"io"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/tasks"
)

// largestTaskAnswer protects our memory. A thousand texts with 1,536 numbers each need about 20 MB.
const largestTaskAnswer = 32 << 20 // 32 MB

// Worker is a provider that can also do what is not a chat, such as turning texts into numbers.
type Worker interface {
	Work(ctx context.Context, request chat.Request) (chat.Completion, error)
}

var taskPaths = map[chat.Task]string{
	chat.Embedding:  "/embeddings",
	chat.Rerank:     "/rerank",
	chat.Moderation: "/moderations",
}

// Work is part of the interface Worker.
func (provider *OpenAIFormat) Work(ctx context.Context, request chat.Request) (chat.Completion, error) {
	answer, err := provider.open(ctx, request, taskPaths[request.Task], tasks.WriteQuestion(request), provider.proof())
	if err != nil {
		return chat.Completion{}, err
	}
	defer answer.Close()
	answer.hasBegun()

	body, err := io.ReadAll(io.LimitReader(answer.body, largestTaskAnswer+1))
	if err != nil {
		return chat.Completion{}, provider.explain(answer.ctx, err, BrokenAnswer)
	}
	if len(body) > largestTaskAnswer {
		return chat.Completion{}, &Failure{
			Kind: CallersMistake, Provider: provider.Name(), Status: http.StatusOK, Explanation: "The answer is too large. Send fewer texts at once.",
		}
	}
	answer.isFinished = true
	whole, err := tasks.ReadAnswer(request, body)
	if err != nil {
		return chat.Completion{}, &Failure{Kind: BrokenAnswer, Provider: provider.Name(), Status: http.StatusOK, Cause: err}
	}
	return whole, nil
}
