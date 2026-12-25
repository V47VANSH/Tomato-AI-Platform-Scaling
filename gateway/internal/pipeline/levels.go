package pipeline

import (
	"context"
	"encoding/json/v2"
	"log/slog"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// This file keeps what a sensitive tool has said away from models that may not read it (docs/decisions/0058). A result goes to
// the caller's program, and comes back to us inside a question to a model. We recognise it there in two ways: by the
// conversation it belongs to, and by the text itself.

// levelsLast is how long we remember. Few conversations go on after a month.
const levelsLast = 30 * 24 * time.Hour

// Levels remembers for all gateways together how sensitive something is. *shared.Redis does.
type Levels interface {
	NoteLevel(ctx context.Context, names []string, level string, lasts time.Duration) error
	NotedLevels(ctx context.Context, names []string) ([]string, error)
}

// levelOf returns how sensitive a question is: at least what its caller says, and at least what tools have said in it.
func (pipeline *Pipeline) levelOf(ctx context.Context, question Question) config.DataLevel {
	names := pipeline.namesOf(question.Caller.Key.Team, question.Session, textsOfTools(question.Request))
	return pipeline.raise(ctx, question.DataLevel, question.Caller.Key.Team, names)
}

func (pipeline *Pipeline) raise(ctx context.Context, level config.DataLevel, team *config.Team, names []string) config.DataLevel {
	if len(names) == 0 {
		return level
	}
	noted, err := pipeline.levels.NotedLevels(ctx, names)
	if err != nil {
		// Nobody can say what is in this conversation, so it counts as the most sensitive that it can be.
		slog.Warn("nobody knows how sensitive a conversation is", "error", err)
		return level.AtLeast(team.ToolsSayUpTo)
	}
	for _, one := range noted {
		level = level.AtLeast(config.DataLevel(one))
	}
	return level
}

// noteLevel remembers what a tool has said, before anybody gets to read it.
func (work *toolCall) noteLevel(ctx context.Context, result ToolResult) *chat.Error {
	level := work.server.ResultLevel
	if config.UsualDataLevel.AtLeast(level) == config.UsualDataLevel {
		return nil // it changes nothing for a question
	}
	texts := result.Texts
	if len(texts) > 1 {
		texts = append(texts[:len(texts):len(texts)], strings.Join(texts, "\n")) // many programs make one text of them
	}
	names := work.pipeline.namesOf(work.question.Caller.Key.Team, work.question.Session, texts)
	if len(names) == 0 {
		return nil
	}
	if err := work.pipeline.levels.NoteLevel(ctx, names, string(level), levelsLast); err != nil {
		slog.Error("the level of a result could not be noted", "request_id", work.question.ID, "error", err)
		return chat.Unavailable("What this tool said is sensitive, and we cannot watch over it at the moment. Please try again.", comeBackSoon)
	}
	return nil
}

// namesOf returns the names under which levels are noted. They are fingerprints, because Redis must not learn what a tool said.
func (pipeline *Pipeline) namesOf(team *config.Team, session string, texts []string) []string {
	if pipeline.levels == nil || pipeline.approvals == nil {
		return nil
	}
	var names []string
	if session != "" { // two teams can use the same name
		names = append(names, pipeline.approvals.Fingerprint("session\n"+team.ID+"\n"+session))
	}
	for _, text := range texts {
		if text = strings.TrimSpace(text); text != "" {
			names = append(names, pipeline.approvals.Fingerprint("result\n"+text))
		}
	}
	return names
}

// textsOfTools returns what tools have said in a conversation, as its caller sends it.
func textsOfTools(request chat.Request) []string {
	var texts []string
	for _, message := range request.Messages {
		if message.Role != "tool" {
			continue
		}
		var text string
		if json.Unmarshal(message.Content, &text) == nil {
			texts = append(texts, text)
			continue
		}
		var parts []struct {
			Text string `json:"text"`
		}
		if json.Unmarshal(message.Content, &parts) == nil {
			for _, part := range parts {
				texts = append(texts, part.Text)
			}
		}
	}
	return texts
}
