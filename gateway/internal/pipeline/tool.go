package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"slices"
	"strings"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

// This file is one call of a tool (docs/decisions/0053). The steps are those of a request to a model: look for personal
// data, apply the policies, check the limits, call, and look at what comes back.

// What a trace says about a call that did not work. The caller reads a sentence and not these.
const (
	toolFailed    = "tool_failed" // its server did not answer
	toolSaysError = "tool_error"  // the tool itself says so
)

// ToolQuestion is a call, with all that we know about it.
type ToolQuestion struct {
	ID        string // it must never be used twice
	Caller    auth.Caller
	Door      string // the address where the caller found the tool: a server, or a virtual one
	Tool      config.OfferedTool
	Arguments jsontext.Value // an object
	ArrivedAt time.Time
	Session   string // of the conversation that it belongs to. Empty: the caller named none
	Labels    map[string]string
	DataLevel config.DataLevel
}

// ToolResult is what a tool said, as the texts in it. Their number and order stay the same, so whoever calls the tool can
// put them back where they were.
type ToolResult struct {
	Texts    []string
	HasError bool // the tool itself says that it did not work
}

// CallTool sends a call. clean are its arguments without personal data, for whoever keeps them. Its error can be a
// *providers.Failure, or anything else.
type CallTool func(ctx context.Context, clean jsontext.Value) (ToolResult, error)

// UseTool takes a call through the steps. The trace is there in any case.
func (pipeline *Pipeline) UseTool(ctx context.Context, question ToolQuestion, call CallTool) (ToolResult, records.Trace, *chat.Error) {
	work := toolCall{pipeline: pipeline, question: question, call: call}
	result, problem := work.run(ctx)
	return result, work.describe(result, problem), problem
}

// toolCall is what the steps share.
type toolCall struct {
	pipeline *Pipeline
	question ToolQuestion
	call     CallTool
	answer   Answer // most of a trace comes from it
	took     time.Duration
	outcome  string // how the server answered. Empty: it was not asked
	server   *config.ToolServer
}

func (work *toolCall) run(ctx context.Context) (ToolResult, *chat.Error) {
	question, tool, team := &work.question, work.question.Tool, work.question.Caller.Key.Team
	work.server = tool.Server
	question.DataLevel = work.pipeline.raise(ctx, question.DataLevel, team, work.pipeline.namesOf(team, question.Session, nil))
	original := chat.Call{Method: "call", ContentType: "application/json", Body: question.Arguments}
	clean, hidden, _ := guardrails.HideInCall(original)
	if !hidden.IsEmpty() {
		question.DataLevel = question.DataLevel.AtLeast(config.Confidential)
	}
	asked := Question{
		ID: question.ID, Caller: question.Caller, ArrivedAt: question.ArrivedAt, Session: question.Session, Labels: question.Labels,
		DataLevel: question.DataLevel, Request: chat.Request{Task: chat.Service, Model: tool.FullName(), Call: &clean},
	}
	work.answer = Answer{
		Findings: Findings{PersonalData: hidden.Counts()},
		story:    story{question: asked, hidden: hidden, route: question.Door, strategy: direct},
	}

	if team.PersonalData == config.RefusePersonalData && !hidden.IsEmpty() {
		return ToolResult{}, refusePersonalData(hidden)
	}
	if !tool.Server.MayGet(question.DataLevel) {
		problem := tooSensitive(fmt.Sprintf("The tool server %q", tool.Server.Name), question.DataLevel)
		problem.Message += " Personal data makes a call confidential."
		return ToolResult{}, problem
	}
	guard := newGuard(asked, question.Door, nil)
	work.answer.guard = guard
	if problem := work.checkArguments(ctx, asked, string(question.Arguments), string(clean.Body)); problem != nil {
		return ToolResult{}, problem
	}
	rules := team.FindToolRules(guard.situation, tool.Tool, question.Arguments)
	if problem := findRefusal(tool, rules); problem != nil {
		return ToolResult{}, problem
	}
	if problem := work.admit(ctx); problem != nil {
		return ToolResult{}, problem
	}
	if tool.NeedsApproval || len(rules) > 0 {
		if problem := work.askPerson(ctx, rules, string(clean.Body)); problem != nil {
			return ToolResult{}, problem
		}
	}

	begin := time.Now()
	result, err := work.call(ctx, clean.Body)
	work.took = time.Since(begin)
	if err != nil {
		return ToolResult{}, work.explain(ctx, err)
	}
	work.outcome = outcomes[Answered]
	return work.checkResult(ctx, asked, result)
}

// checkArguments lets the policies look at a call before it leaves. A tool gets the call as it is, so what a policy would hide
// is refused: a sign in place of a value would break what the tool does with it.
func (work *toolCall) checkArguments(ctx context.Context, asked Question, original, clean string) *chat.Error {
	guard, name := work.answer.guard, work.question.Tool.Name
	guard.isService = true
	if judge := guard.watchAnswer(""); judge != nil {
		piece := guardrails.Piece{Place: guardrails.BeforeTool, Text: name + " " + original}
		if _, err := judge(piece); err != nil {
			return asProblem(err)
		}
	}
	return work.pipeline.checkOutside(ctx, asked, guard, map[guardrails.Place][]string{guardrails.BeforeTool: {name + " " + clean}})
}

// checkResult lets them look at what the tool said. This goes to a model as a text, so here something can be hidden.
func (work *toolCall) checkResult(ctx context.Context, asked Question, result ToolResult) (ToolResult, *chat.Error) {
	guard := work.answer.guard
	guard.isService = false
	for _, policy := range guard.policies {
		if !policy.LooksAt(guardrails.AfterTool) || !policy.AppliesTo(guard.situation) {
			continue
		}
		for _, check := range policy.Checks {
			if problem := guard.checkTexts(policy, check, guardrails.AfterTool, result.Texts); problem != nil {
				return ToolResult{}, problem
			}
		}
	}
	result.Texts = slices.Clone(result.Texts)
	outside := make([]string, len(result.Texts)) // for others, without personal data
	for position, text := range result.Texts {
		result.Texts[position] = guard.removal.From(text)
		outside[position] = work.answer.story.hidden.HideText(result.Texts[position])
	}
	problem := work.pipeline.checkOutside(ctx, asked, guard, map[guardrails.Place][]string{guardrails.AfterTool: outside})
	if problem == nil {
		problem = work.noteLevel(ctx, result)
	}
	if problem != nil {
		return ToolResult{}, problem
	}
	return result, nil
}

// admit counts the call. Tools cost nothing here, so only the requests per minute of a key matter.
func (work *toolCall) admit(ctx context.Context) *chat.Error {
	key := *work.question.Caller.Key
	if key.PerMinute == nil {
		return nil
	}
	key.CountsAs += "/tools" // an agent often calls several of them for each question to a model
	admission, refusal, err := work.pipeline.limiter.Admit(ctx, limits.Ask{Request: work.question.ID, Key: &key, IsTool: true})
	switch {
	case err != nil:
		return cannotCheckLimits(work.answer.story.question, err)
	case refusal != nil:
		return explainRefusal(refusal, &key)
	}
	if err := work.pipeline.limiter.Settle(context.WithoutCancel(ctx), admission, limits.Amount{}, nil); err != nil {
		slog.Error("a call of a tool was not settled", "request_id", work.question.ID, "error", err)
	}
	return nil
}

func (work *toolCall) explain(ctx context.Context, err error) *chat.Error {
	if problem, isOurs := errors.AsType[*chat.Error](err); isOurs { // we did not even ask the server
		return problem
	}
	if ctx.Err() != nil {
		work.outcome = outcomes[string(providers.CallerLeft)]
		return callerLeft
	}
	work.outcome = outcomes[string(providers.Unreachable)]
	if errors.Is(err, context.DeadlineExceeded) {
		work.outcome = outcomes[string(providers.TimedOut)]
	}
	slog.Warn("a tool server did not answer", "request_id", work.question.ID, "server", work.server.Name, "error", err)
	return &chat.Error{
		Status: http.StatusBadGateway, Code: toolFailed,
		Message: fmt.Sprintf("The tool server %q did not answer this call. Nobody knows whether it did something all the same.", work.server.Name),
	}
}

// describe tells what happened. The arguments and the result are in it without personal data.
func (work *toolCall) describe(result ToolResult, problem *chat.Error) records.Trace {
	trace := work.answer.Trace()
	trace.Kind, trace.StatusCode = "tool", http.StatusOK
	if work.outcome != "" {
		trace.ServedProvider, trace.ServedModel = &work.server.Name, &work.question.Tool.Tool.Name
		trace.Attempts = []records.Attempt{{
			Number: 1, Provider: work.server.Name, Model: work.question.Tool.Tool.Name, Outcome: work.outcome, Breaker: "closed",
			LatencyMs: work.took.Milliseconds(),
		}}
	}
	if len(result.Texts) > 0 {
		answer, text := said{}, strings.Join(result.Texts, "\n")
		answer.add(chat.Delta{Content: &text})
		trace.Response = answer.describe(work.answer.story.hide)
	}
	switch {
	case problem != nil:
		trace.StatusCode, trace.ErrorCode = problem.Status, &problem.Code
	case result.HasError:
		code := toolSaysError
		trace.ErrorCode = &code
	}
	total := time.Since(work.question.ArrivedAt)
	trace.TotalMs, trace.OverheadMs = inMilliseconds(total), inMilliseconds(total-work.took-work.answer.guard.waitedOutside())
	return trace
}

// waitedOutside also works for a call that was refused before there was a guard.
func (guard *guard) waitedOutside() time.Duration {
	if guard == nil {
		return 0
	}
	return guard.waited
}

func inMilliseconds(duration time.Duration) float64 {
	return float64(duration) / float64(time.Millisecond)
}
