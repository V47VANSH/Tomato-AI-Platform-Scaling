package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"fmt"
	"slices"
	"strings"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// holdToFormat checks an answer against the caller's JSON schema. If it is wrong, the same model is asked once more, and
// told what was wrong.
func (pipeline *Pipeline) holdToFormat(ctx context.Context, question Question, request inspected, answer *Answer) *chat.Error {
	wrong, problems, tooMuch := findProblems(request, answer.Whole)
	if tooMuch != nil || problems == nil {
		return tooMuch
	}
	if !question.Caller.Key.Team.RepairsSchema {
		return chat.WrongFormat("The answer does not follow your JSON schema: " + strings.Join(problems, "; "))
	}

	answer.Findings.Repairs++
	question.Request = askAgain(question.Request, request.hidden, wrong, problems)
	hasAnswered, problem := pipeline.askModel(ctx, question, answer.choice, answer)
	if problem == callerLeft {
		return problem
	}
	if !hasAnswered { // the model is broken now, or there is no time left
		return chat.WrongFormat("The answer does not follow your JSON schema, and could not be repaired: " + strings.Join(problems, "; "))
	}
	_, problems, tooMuch = findProblems(request, answer.Whole)
	if tooMuch != nil || problems == nil {
		return tooMuch
	}
	return chat.WrongFormat("The answer does not follow your JSON schema, also after one repair: " + strings.Join(problems, "; "))
}

// findProblems returns the first text of an answer that breaks the schema, and what is wrong with it. What the caller will
// see is checked, so with the personal data in it.
func findProblems(request inspected, answer *chat.Completion) (wrong string, problems []string, tooMuch *chat.Error) {
	for position, choice := range request.hidden.RestoreAnswer(*answer).Choices {
		if choice.Message.Content == nil {
			continue // the model calls a tool instead of answering
		}
		problems, tooMuch := request.format.Check(*choice.Message.Content)
		if tooMuch != nil || problems != nil {
			return *answer.Choices[position].Message.Content, problems, tooMuch
		}
	}
	return "", nil, nil
}

// askAgain adds the wrong answer and its problems to the conversation. A problem can repeat a part of the answer, and with
// it a phone number, so it is hidden like everything else.
func askAgain(request chat.Request, hidden *guardrails.Hidden, wrong string, problems []string) chat.Request {
	please := fmt.Sprintf("Your answer does not follow the required JSON schema:\n- %s\nAnswer again, only with the corrected JSON.",
		hidden.HideText(strings.Join(problems, "\n- ")))
	request.Original = nil // it does not know about this
	request.Messages = append(slices.Clone(request.Messages), say("assistant", hidden.HideText(wrong)), say("user", please))
	return request
}

func say(role, text string) chat.Message {
	quoted, _ := jsontext.AppendQuote(nil, text) // fails only for letters that are not UTF-8, and replaces them
	return chat.Message{Role: role, Content: quoted}
}
