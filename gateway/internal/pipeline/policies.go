package pipeline

import (
	"fmt"
	"slices"
	"strings"
	"time"
	"unicode/utf8"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// PolicyFinding is what one check of one policy found at one place. It never says what the text was.
type PolicyFinding struct {
	Policy *config.Policy
	Check  guardrails.CheckKind
	Place  guardrails.Place
	Action string // what was done about it, in the past tense
	Count  int
}

// What was done.
const (
	refused = "refused"
	hidden  = "hidden"
	noted   = "noted"
	failed  = "failed" // the check could not work, and the request went on without it
)

// guard applies the policies of a team to one request and to its answer. It belongs to that request alone.
type guard struct {
	policies  []*config.Policy
	situation config.Situation
	isService bool // it is for a web service, and not for a model
	findings  []PolicyFinding
	removal   guardrails.Removal // what has to go out of the text
	waited    time.Duration      // for checks that ask somebody else
}

// newGuard returns the policies that are meant for this request. Conditions about models are looked at with all models that
// may be asked: nobody knows yet which of them will answer.
func newGuard(question Question, route string, choices []choice) *guard {
	guard := &guard{isService: question.Request.Task == chat.Service, situation: config.Situation{Key: question.Caller.Key, Labels: question.Labels, Route: route}}
	for _, choice := range choices {
		guard.situation.Models = append(guard.situation.Models, choice.model.Name)
	}
	guard.policies = question.Caller.Key.Team.Policies
	return guard
}

// applyPolicies lets the policies look at a question. Whatever has to go out of it is gone afterwards, also in the trace.
func (pipeline *Pipeline) applyPolicies(question *Question, request *inspected, choices []choice, answer *Answer) *chat.Error {
	guard := newGuard(*question, answer.story.route, choices)
	answer.guard = guard
	if problem := guard.checkQuestion(request.original); problem != nil || guard.removal.IsEmpty() {
		return problem
	}
	// From the original once more: a value to remove can have personal data in it, and is not to be found without it.
	without, err := guard.removal.FromRequest(request.original)
	if err == nil {
		without.Stream = question.Request.Stream
		question.Request, request.hidden, err = guardrails.HidePersonalData(without)
	}
	if err != nil {
		return chat.InvalidRequest("", "The body is not valid JSON.")
	}
	answer.story.question.Request, answer.story.hidden = question.Request, request.hidden
	return nil
}

// checkQuestion looks at a request before it leaves. original is what the caller wrote, and texts are read from it, because a
// secret can have a phone number in it. The guard remembers in removal what has to be hidden.
func (guard *guard) checkQuestion(original chat.Request) *chat.Error {
	if !guard.hasWork(guardrails.InQuestion, guardrails.AfterTool) {
		return nil
	}
	texts, err := guardrails.TextsOf(original)
	if err != nil {
		return chat.InvalidRequest("", "The body is not valid JSON.")
	}
	for _, policy := range guard.policies {
		if !policy.AppliesTo(guard.situation) {
			continue
		}
		for _, check := range policy.Checks {
			if policy.LooksAt(guardrails.InQuestion) {
				if problem := guard.checkTexts(policy, check, guardrails.InQuestion, questionFor(check, original, texts)); problem != nil {
					return problem
				}
			}
			if policy.LooksAt(guardrails.AfterTool) {
				if problem := guard.checkTexts(policy, check, guardrails.AfterTool, texts.Tools); problem != nil {
					return problem
				}
			}
		}
	}
	return nil
}

// questionFor returns the texts that a check has to read. The texts of embeddings and other tasks are documents, and not what
// somebody asks. So a topic or a long text is no reason to refuse them, but a secret is.
func questionFor(check config.PolicyCheck, original chat.Request, texts guardrails.Texts) []string {
	if check.ReadsEverything() || original.Task == chat.Service {
		return texts.All
	}
	return texts.Users // a task has none
}

func (guard *guard) hasWork(places ...guardrails.Place) bool {
	return slices.ContainsFunc(guard.policies, func(policy *config.Policy) bool {
		return slices.ContainsFunc(places, policy.LooksAt)
	})
}

// checkTexts lets one check look at the texts of one place.
func (guard *guard) checkTexts(policy *config.Policy, check config.PolicyCheck, place guardrails.Place, texts []string) *chat.Error {
	if check.AsksOutside() {
		return nil // outside_checks.go does that, when these here are done
	}
	if check.IsBroken {
		return guard.checkHasFailed(policy, check, place)
	}
	if check.Kind == guardrails.Labels {
		if place != guardrails.InQuestion {
			return nil
		}
		return guard.act(policy, check, place, guard.missingLabels(check.Labels))
	}
	var found []string
	for _, text := range texts {
		found = append(found, check.Find(text)...)
	}
	return guard.act(policy, check, place, found)
}

func (guard *guard) missingLabels(wanted []string) []string {
	var missing []string
	for _, label := range wanted {
		if guard.situation.Labels[label] == "" {
			missing = append(missing, label)
		}
	}
	return missing
}

// act does what the policy wants about the values that a check found.
func (guard *guard) act(policy *config.Policy, check config.PolicyCheck, place guardrails.Place, found []string) *chat.Error {
	if len(found) == 0 {
		return nil
	}
	action := check.WhenFound
	if policy.OnlyWatches {
		action = config.Note
	}
	if action == config.Hide && guard.isService {
		action = config.Refuse // a sign in place of a value would break what the service does with it
	}
	switch action {
	case config.Note:
		guard.note(policy, check.Kind, place, noted, len(found))
		return nil
	case config.Hide:
		guard.note(policy, check.Kind, place, hidden, len(found))
		for _, value := range found {
			guard.removal.Add(value, check.Sign)
		}
		return nil
	}
	guard.note(policy, check.Kind, place, refused, len(found))
	return refuseByPolicy(policy, reasonOf(check, found), place)
}

func (guard *guard) checkHasFailed(policy *config.Policy, check config.PolicyCheck, place guardrails.Place) *chat.Error {
	if check.PassesIfFailed || policy.OnlyWatches {
		guard.note(policy, check.Kind, place, failed, 1)
		return nil
	}
	guard.note(policy, check.Kind, place, refused, 1)
	return refuseByPolicy(policy, "one of its checks does not work at the moment", place)
}

// note counts. A streamed answer is checked sentence by sentence, and all of them make one line.
func (guard *guard) note(policy *config.Policy, check guardrails.CheckKind, place guardrails.Place, action string, count int) {
	for position := range guard.findings {
		known := &guard.findings[position]
		if known.Policy == policy && known.Check == check && known.Place == place && known.Action == action {
			known.Count += count
			return
		}
	}
	guard.findings = append(guard.findings, PolicyFinding{Policy: policy, Check: check, Place: place, Action: action, Count: count})
}

// watchAnswer returns the judge for an answer of this model, or nil if no policy looks at answers.
func (guard *guard) watchAnswer(model string) guardrails.Judge {
	if !guard.hasWork(guardrails.InAnswer, guardrails.BeforeTool) {
		return nil
	}
	guard.situation.Models = []string{model}
	guard.removal = guardrails.Removal{} // what the question had is another matter
	var policies []*config.Policy
	for _, policy := range guard.policies {
		if policy.AppliesTo(guard.situation) {
			policies = append(policies, policy)
		}
	}
	return func(piece guardrails.Piece) (string, error) {
		for _, policy := range policies {
			if !policy.LooksAt(piece.Place) {
				continue
			}
			for _, check := range policy.Checks {
				if problem := guard.checkPiece(policy, check, piece); problem != nil {
					return "", problem
				}
			}
		}
		return guard.removal.From(piece.Text), nil
	}
}

func (guard *guard) checkPiece(policy *config.Policy, check config.PolicyCheck, piece guardrails.Piece) *chat.Error {
	switch {
	case check.Kind == guardrails.Labels || !check.Suits(piece):
		return nil
	case check.Kind == guardrails.Length && !check.IsBroken:
		if !check.IsTooLong(piece.Text, piece.Before) {
			return nil
		}
		return guard.act(policy, check, piece.Place, []string{piece.Text})
	}
	return guard.checkTexts(policy, check, piece.Place, []string{piece.Text})
}

// guardAnswer checks a whole answer, before the personal data comes back into it. So the caller's own phone number is never
// found here, only what the model said by itself.
func (guard *guard) guardAnswer(answer chat.Completion, model string) (chat.Completion, *chat.Error) {
	judge := guard.watchAnswer(model)
	if judge == nil {
		return answer, nil
	}
	if answer.Reply != nil {
		return answer, guard.guardReply(judge, answer.Reply)
	}
	changed, err := guardrails.JudgeAnswer(answer, judge)
	if err != nil {
		return answer, asProblem(err)
	}
	changed.Original = guard.removal.FromJSON(answer.Original) // the same answer in the caller's own format
	return changed, nil
}

// guardReply looks at what a web service said. Something that is no text cannot be read, and goes on.
func (guard *guard) guardReply(judge guardrails.Judge, reply *chat.Reply) *chat.Error {
	if !utf8.Valid(reply.Body) {
		return nil
	}
	if _, err := judge(guardrails.Piece{Place: guardrails.InAnswer, Text: string(reply.Body)}); err != nil {
		return asProblem(err)
	}
	return nil
}

// guardStream does the same while the answer arrives. A refused answer ends there: what has left before was harmless, and the
// provider is told to stop.
func (guard *guard) guardStream(stream *watchedStream, model string) guardrails.Stream {
	judge := guard.watchAnswer(model)
	if judge == nil {
		return stream
	}
	return guardrails.JudgeStream(stream, func(piece guardrails.Piece) (string, error) {
		text, err := judge(piece)
		if err != nil {
			stream.stop()
		}
		return text, err
	})
}

func asProblem(err error) *chat.Error {
	if problem, isOurs := err.(*chat.Error); isOurs { //nolint:errorlint // a judge returns nothing else, and never wraps it
		return problem
	}
	return chat.Unavailable("The answer could not be checked.", comeBackSoon)
}

func refuseByPolicy(policy *config.Policy, reason string, place guardrails.Place) *chat.Error {
	message := policy.Message
	if message == "" {
		whose := "your team"
		if policy.IsCompanys {
			whose = "the company"
		}
		message = fmt.Sprintf("The policy %q of %s does not allow this %s: %s.", policy.Name, whose, placeNames[place], reason)
	}
	return chat.GuardrailRefused(message, place == guardrails.InQuestion || place == guardrails.AfterTool)
}

var placeNames = map[guardrails.Place]string{
	guardrails.InQuestion: "request", guardrails.AfterTool: "result of a tool",
	guardrails.InAnswer: "answer", guardrails.BeforeTool: "tool call",
}

// reasonOf says what was found, and never the value: an error is written into logs. Only names of labels may be said.
func reasonOf(check config.PolicyCheck, found []string) string {
	if check.Kind == guardrails.Labels {
		return "these labels are missing: " + strings.Join(found, ", ")
	}
	return reasons[check.Kind]
}

var reasons = map[guardrails.CheckKind]string{
	guardrails.PersonalData:       "it has personal data",
	guardrails.Topics:             "it is about a blocked topic",
	guardrails.Secrets:            "it has a key or a password",
	guardrails.Words:              "it has a blocked word",
	guardrails.HiddenInstructions: "it tries to change the rules of the model",
	guardrails.SQL:                "it has SQL that changes data",
	guardrails.Code:               "it has program code",
	guardrails.Links:              "it has a link to a website that is not allowed",
	guardrails.Length:             "it is too long",
	guardrails.Harmful:            "a moderation model found it harmful",
	guardrails.Web:                "a check of the company refused it",
}
