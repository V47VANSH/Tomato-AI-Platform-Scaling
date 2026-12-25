package pipeline

import (
	"context"
	"fmt"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
)

// This file is about calls of tools that a person must allow first (docs/decisions/0056). Nothing waits here: the caller is
// told that the call waits, and sends exactly the same call again when somebody has allowed it.

// What a trace says about such a call.
const (
	approvalNeeded  = "approval_needed"
	approvalRefused = "approval_refused"
)

const timeToAskAboutCall = 5 * time.Second

// Approvals knows what people have decided.
type Approvals interface {
	AskAboutCall(ctx context.Context, call config.WaitingCall) (config.Decision, error)
	// Fingerprint returns the same for the same text, and nobody without our key can find out the text by trying.
	Fingerprint(text string) string
}

func findRefusal(tool config.OfferedTool, rules []*config.ToolRule) *chat.Error {
	for _, rule := range rules {
		if rule.Refuses {
			return chat.PermissionDenied(fmt.Sprintf("The rule %q does not allow this call of %q. It did not happen.", rule.Name, tool.FullName()))
		}
	}
	return nil
}

// askPerson returns nil if somebody has allowed exactly this call and it has not happened since.
func (work *toolCall) askPerson(ctx context.Context, rules []*config.ToolRule, withoutPersonalData string) *chat.Error {
	question, tool, key := &work.question, work.question.Tool, work.question.Caller.Key
	call := config.WaitingCall{
		TeamID: key.Team.ID, ToolID: tool.ID, Tool: tool.FullName(), Effect: string(tool.Effect), Arguments: withoutPersonalData,
		Application: key.Application, RequestID: question.ID,
	}
	var names []string
	for _, rule := range rules {
		names = append(names, rule.Name)
	}
	call.Why = strings.Join(names, ", ")

	who := fmt.Sprintf("application %q in %q", key.Application, key.Environment)
	switch person := key.Person(); {
	case key.OwnerKind == config.OwnedByAgent:
		who = fmt.Sprintf("agent %s for person %q", key.ActorID, person)
	case person != "":
		who = "person " + person
	}
	if person := key.Person(); person != "" {
		call.PersonID = &person // also through an agent: nobody allows what they have asked for themselves
	}
	values := question.Arguments.Clone()
	if values.Canonicalize() != nil { // the same values in another order, or with other spaces, are the same call
		return chat.InvalidRequest("arguments", "The arguments of this call cannot be read.")
	}
	approvals := work.pipeline.approvals
	if approvals == nil {
		return cannotAsk(tool)
	}
	// No part has a line break, so no text can stand for two different calls.
	call.Fingerprint = approvals.Fingerprint(strings.Join([]string{key.Team.ID, who, tool.ID, string(values)}, "\n"))

	ctx, stop := context.WithTimeout(ctx, timeToAskAboutCall)
	defer stop()
	decision, err := approvals.AskAboutCall(ctx, call)
	if err != nil {
		slog.Error("nobody could be asked about a call of a tool", "request_id", question.ID, "error", err)
		return cannotAsk(tool)
	}
	switch decision.Status {
	case "approved":
		return nil
	case "refused":
		return &chat.Error{Status: http.StatusForbidden, Code: approvalRefused,
			Message: fmt.Sprintf("A person has refused this call of %q, and it did not happen. The reason: %s", tool.FullName(), decision.Reason)}
	}
	return &chat.Error{Status: http.StatusForbidden, Code: approvalNeeded, WaitingCall: decision.ID, Message: fmt.Sprintf(
		"This call of %q waits for the approval of a person (waiting call %s). Nothing has happened yet. After the approval, send exactly "+
			"the same call again, with the same values. Do not try to reach the same thing in another way.", tool.FullName(), decision.ID)}
}

func cannotAsk(tool config.OfferedTool) *chat.Error {
	return &chat.Error{Status: http.StatusServiceUnavailable, Code: chat.CodeServiceUnavailable,
		Message: fmt.Sprintf("This call of %q needs the approval of a person, and we cannot ask for it at the moment. It did not happen.", tool.FullName())}
}
