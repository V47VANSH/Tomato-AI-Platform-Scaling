package pipeline

import (
	"context"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

// Conversations remembers for all gateways together which model answered a conversation. *shared.Redis does. Without an
// answer from it, a conversation may change its model, and nothing else happens.
type Conversations interface {
	ModelOf(ctx context.Context, conversation string) (model string, isKnown bool)
	Remember(ctx context.Context, conversation, model string, lasts time.Duration)
}

// conversationIn is the name under which a conversation is remembered, or empty if it is not. Two teams can use the same name
// for a session, and one session can go through several routes.
func conversationIn(question Question, route *config.Route) string {
	if question.Session == "" || route == nil || route.KeepsModelFor == 0 {
		return ""
	}
	return question.Caller.Key.Team.ID + "/" + route.ID + "/" + question.Session
}

// rememberLater prepares the note about who answered. It is made after the last word has left, so that nobody waits for it.
func (pipeline *Pipeline) rememberLater(answer *Answer) {
	route, model := answer.story.keptBy, answer.Model.Name
	conversation := conversationIn(answer.story.question, route)
	if conversation == "" || pipeline.conversations == nil {
		return
	}
	answer.remember = func(ctx context.Context) {
		pipeline.conversations.Remember(context.WithoutCancel(ctx), conversation, model, route.KeepsModelFor)
	}
}
