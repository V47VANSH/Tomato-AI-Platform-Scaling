package pipeline

import (
	"context"
	"encoding/json/v2"
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"
	"uuid"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
	"tomato-ai-platform/gateway/internal/providers"
)

// This file is for the checks that ask somebody else: a moderation model, or a web service of the company. They get the text
// without personal data, and only when everything that we can check ourselves was content.

// longestCheck is how long all of them together may keep a caller waiting.
const longestCheck = 5 * time.Second

// outsideCheck is one check with the text that it has to look at.
type outsideCheck struct {
	policy *config.Policy
	check  config.PolicyCheck
	place  guardrails.Place
	text   string
	route  string // of the request, because a limit can be about it
}

var placesOutside = []guardrails.Place{guardrails.InQuestion, guardrails.AfterTool, guardrails.InAnswer, guardrails.BeforeTool}

type verdict int

const (
	isGood verdict = iota
	isBad
	isUnknown // it could not be checked
)

// asksOutside says whether an answer has to be whole before it can go out: somebody outside cannot be asked after each
// sentence. Nobody knows yet which model will answer, so one that a policy is meant for is enough.
func (guard *guard) asksOutside() bool {
	return slices.ContainsFunc(guard.policies, func(policy *config.Policy) bool {
		if !policy.AsksOutside() || !(policy.LooksAt(guardrails.InAnswer) || policy.LooksAt(guardrails.BeforeTool)) {
			return false
		}
		return slices.ContainsFunc(guard.situation.Models, func(model string) bool {
			situation := guard.situation
			situation.Models = []string{model}
			return policy.AppliesTo(situation)
		})
	})
}

// checkOutside asks everybody at the same time. texts says what there is to look at in each place.
func (pipeline *Pipeline) checkOutside(ctx context.Context, question Question, guard *guard, texts map[guardrails.Place][]string) *chat.Error {
	var checks []outsideCheck
	for _, policy := range guard.policies {
		if !policy.AsksOutside() || !policy.AppliesTo(guard.situation) {
			continue
		}
		for _, check := range policy.Checks {
			for _, place := range placesOutside {
				if text := strings.Join(texts[place], "\n\n"); check.AsksOutside() && policy.LooksAt(place) && text != "" {
					checks = append(checks, outsideCheck{policy: policy, check: check, place: place, text: text, route: guard.situation.Route})
				}
			}
		}
	}
	if len(checks) == 0 {
		return nil
	}

	begin := time.Now()
	limited, stop := context.WithTimeoutCause(ctx, longestCheck, providers.ErrTooLong)
	defer stop()
	verdicts := make([]verdict, len(checks))
	var all sync.WaitGroup
	for number, check := range checks {
		all.Go(func() { verdicts[number] = pipeline.askOutside(limited, question, check) })
	}
	all.Wait()
	guard.waited += time.Since(begin)
	if ctx.Err() != nil {
		return callerLeft
	}

	for number, check := range checks {
		var problem *chat.Error
		switch verdicts[number] {
		case isBad:
			problem = guard.act(check.policy, check.check, check.place, []string{check.text})
		case isUnknown:
			problem = guard.checkHasFailed(check.policy, check.check, check.place)
		}
		if problem != nil {
			return problem
		}
	}
	return nil
}

// askOutside asks one model or service, and pays for it.
func (pipeline *Pipeline) askOutside(ctx context.Context, question Question, check outsideCheck) verdict {
	model := check.check.Model
	if check.check.IsBroken || !model.MayGet(question.DataLevel) {
		return isUnknown
	}
	request := writeCheck(model, check)

	// A bill of its own, because the bill of the request has the prices of another model. It counts for the budgets, but not
	// as one more request of this key.
	key := *question.Caller.Key
	key.PerMinute = nil
	question.Caller.Key = &key
	question.ID, question.Request, question.isCheck = uuid.NewV7().String(), request, true
	answer := Answer{story: story{route: check.route}}
	if problem := pipeline.openBill(ctx, question, choice{model: model}, &answer); problem != nil {
		return isUnknown
	}
	defer answer.Finish(ctx)
	if isAdmitted, _ := pipeline.admitModel(ctx, question, choice{model: model}, answer.bill); !isAdmitted {
		return isUnknown
	}

	permit := pipeline.enter(question, model)
	if permit == nil {
		return isUnknown // it is resting, because it failed lately
	}
	if failure := pipeline.tryTask(ctx, request, model, permit, &answer); failure != nil {
		return isUnknown
	}
	return readVerdict(model, check, answer.Whole)
}

func writeCheck(model *config.Model, check outsideCheck) chat.Request {
	if model.Kind == config.Moderation {
		body := write(map[string]string{"input": check.text})
		return chat.Request{Model: model.UpstreamName, Task: chat.Moderation, Unknown: body}
	}
	approved, _ := chat.ReadApprovedCall(model.UpstreamName)
	body := write(struct {
		Policy string           `json:"policy"`
		Place  guardrails.Place `json:"place"`
		Text   string           `json:"text"`
	}{check.policy.Name, check.place, check.text})
	return chat.Request{Model: model.UpstreamName, Task: chat.Service, Call: &chat.Call{
		Method: approved.Method, ContentType: "application/json", Accept: "application/json", Body: body,
	}}
}

// readVerdict never takes an answer that it does not understand for a yes.
func readVerdict(model *config.Model, check outsideCheck, answer *chat.Completion) verdict {
	if model.Kind == config.Moderation {
		var told struct {
			Results []struct {
				IsFlagged  bool            `json:"flagged"`
				Categories map[string]bool `json:"categories"`
			} `json:"results"`
		}
		if json.Unmarshal(answer.Original, &told) != nil || len(told.Results) == 0 {
			return isUnknown
		}
		wanted := check.check.Categories
		for _, result := range told.Results {
			hasWanted := slices.ContainsFunc(wanted, func(category string) bool { return result.Categories[category] })
			if hasWanted || (len(wanted) == 0 && result.IsFlagged) {
				return isBad
			}
		}
		return isGood
	}

	var told struct {
		IsAllowed *bool `json:"allowed"`
	}
	if answer.Reply.Status != http.StatusOK || json.Unmarshal(answer.Reply.Body, &told) != nil || told.IsAllowed == nil {
		return isUnknown
	}
	if *told.IsAllowed {
		return isGood
	}
	return isBad
}

// asksOutsideAboutQuestion says whether somebody has to look at this question before it may leave.
func (guard *guard) asksOutsideAboutQuestion() bool {
	return slices.ContainsFunc(guard.policies, func(policy *config.Policy) bool {
		looksAtIt := policy.LooksAt(guardrails.InQuestion) || policy.LooksAt(guardrails.AfterTool)
		return looksAtIt && policy.AsksOutside() && policy.AppliesTo(guard.situation)
	})
}

// checkQuestionOutside comes after the limits: a request that is over its budget must not cost anything more.
func (pipeline *Pipeline) checkQuestionOutside(ctx context.Context, question Question, guard *guard) *chat.Error {
	if !slices.ContainsFunc(guard.policies, (*config.Policy).AsksOutside) {
		return nil
	}
	texts, err := guardrails.TextsOf(question.Request)
	if err != nil {
		return chat.InvalidRequest("", "The body is not valid JSON.")
	}
	asked := texts.Users
	if guard.isService {
		asked = texts.All
	}
	return pipeline.checkOutside(ctx, question, guard, map[guardrails.Place][]string{
		guardrails.InQuestion: asked, guardrails.AfterTool: texts.Tools,
	})
}

func (pipeline *Pipeline) checkAnswerOutside(ctx context.Context, question Question, guard *guard, answer chat.Completion) *chat.Error {
	texts := map[guardrails.Place][]string{}
	if answer.Reply != nil {
		texts[guardrails.InAnswer] = []string{string(answer.Reply.Body)}
	}
	for _, choice := range answer.Choices {
		if choice.Message.Content != nil && question.Request.Task == "" { // the answer to a task has no words
			texts[guardrails.InAnswer] = append(texts[guardrails.InAnswer], *choice.Message.Content)
		}
		for _, call := range choice.Message.ToolCalls {
			texts[guardrails.BeforeTool] = append(texts[guardrails.BeforeTool], call.Function.Name+" "+call.Function.Arguments)
		}
	}
	return pipeline.checkOutside(ctx, question, guard, texts)
}
