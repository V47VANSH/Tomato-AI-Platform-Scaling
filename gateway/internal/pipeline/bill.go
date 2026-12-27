package pipeline

import (
	"context"
	"encoding/json/v2"
	"log/slog"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/records"
)

// Limiter decides whether a team may send one more request. *limits.Keeper does.
type Limiter interface {
	Admit(ctx context.Context, ask limits.Ask) (*limits.Admission, *limits.Refusal, error)
	Settle(ctx context.Context, admission *limits.Admission, used limits.Amount, record []byte) error
}

// Book is where usage is written down as well. *journal.Journal is one.
type Book interface {
	Add(entry journal.Entry)
}

// bill is what one request costs: first an estimate, in the end the truth. It has one model, because a caller only pays for
// the model that answered. What another one said before it broke off is on us.
type bill struct {
	question  Question
	limiter   Limiter
	book      Book
	admission *limits.Admission
	calls     []*meter // more than one if the answer had to be repaired

	situation config.Situation             // for the limits that also ask which model it is
	parts     map[string]*limits.Admission // what these limits said, by model. nil: none counts for that model
	refusal   *limits.Refusal              // of the last model that has nothing left. nil: there was none
	isFree    bool                         // the answer was in our cache. It costs nothing, and is a request all the same
}

// openBill asks whether the request fits into all limits, and reserves what it will probably cost with this model.
func (pipeline *Pipeline) openBill(ctx context.Context, question Question, choice choice, answer *Answer) *chat.Error {
	key, model := question.Caller.Key, choice.model
	expected := expectedUsage(question, choice)
	situation := config.Situation{Key: key, Labels: question.Labels, Route: answer.story.route}

	admission, refusal, err := pipeline.limiter.Admit(ctx, limits.Ask{
		Request: question.ID, Key: key, Limits: key.Team.FindLimits(situation), Estimate: question.amountOf(model, expected),
		CanWait: question.canWait(),
	})
	if err != nil {
		return cannotCheckLimits(question, err)
	}
	answer.PerMinute = key.PerMinute
	if refusal != nil {
		if refusal.Reason == limits.TooManyRequests {
			answer.PlacesLeft = new(0)
		}
		return explainRefusal(refusal, key)
	}
	answer.PlacesLeft = admission.PlacesLeft
	answer.bill = &bill{question: question, limiter: pipeline.limiter, book: pipeline.book, admission: admission, situation: situation, parts: map[string]*limits.Admission{}}
	pipeline.book.Add(journal.Entry{Event: journal.Reserved, Request: question.ID, Usage: answer.bill.record(model, expected, true)})
	return nil
}

// admitModel asks the limits that are about this one model or its provider account. If nothing is left, the next model of the route can still answer.
func (pipeline *Pipeline) admitModel(ctx context.Context, question Question, choice choice, bill *bill) (isAdmitted bool, problem *chat.Error) {
	model := choice.model
	if _, wasAsked := bill.parts[model.Name]; wasAsked {
		return true, nil
	}
	bill.situation.Models, bill.situation.Provider = []string{model.Name}, model.Facts.Provider
	counted := question.Caller.Key.Team.FindModelLimits(bill.situation)
	if len(counted) == 0 {
		return true, nil // nearly always, and then Redis is not asked
	}
	admission, refusal, err := pipeline.limiter.Admit(ctx, limits.Ask{
		Request: question.ID + "/" + model.ID, Key: question.Caller.Key, Limits: counted,
		Estimate: question.amountOf(model, expectedUsage(question, choice)), IsPart: true, CanWait: question.canWait(),
	})
	if err != nil {
		return false, cannotCheckLimits(question, err)
	}
	if refusal != nil {
		bill.refusal = refusal
		return false, nil
	}
	bill.parts[model.Name] = admission
	return true, nil
}

func cannotCheckLimits(question Question, err error) *chat.Error {
	slog.Error("a request was refused, because the limits cannot be checked", "request_id", question.ID, "error", err)
	return chat.Unavailable("Limits cannot be checked at the moment. Please try again.", comeBackSoon)
}

func expectedUsage(question Question, choice choice) chat.Usage {
	model, request := choice.model, choice.request(question.Request)
	expected := chat.Usage{
		PromptTokens:     expectedInput(request, model),
		CompletionTokens: min(expectedAnswer(request), model.Facts.ContextWindow),
	}
	if model.CacheWritePrice > model.Facts.InputPrice { // the provider may write down the whole question
		expected = expected.WithCache(chat.CacheDetails{Written: expected.PromptTokens})
	}
	return expected
}

// begin starts to count one more call to a provider.
func (bill *bill) begin(model *config.Model, request chat.Request) *meter {
	call := &meter{model: model, questionTokens: expectedInput(request, model)}
	bill.calls = append(bill.calls, call)
	return call
}

// forget takes the last call off the bill.
func (bill *bill) forget() {
	bill.calls = bill.calls[:len(bill.calls)-1]
}

// total adds up all calls.
func (bill *bill) total() (usage chat.Usage, isEstimated bool) {
	if len(bill.calls) == 1 {
		return bill.calls[0].used() // with the provider's extra fields
	}
	var cache chat.CacheDetails
	for _, call := range bill.calls {
		used, isGuess := call.used()
		cache.Read += used.FromCache().Read
		cache.Written += used.FromCache().Written
		usage.PromptTokens += used.PromptTokens
		usage.CompletionTokens += used.CompletionTokens
		usage.TotalTokens += used.TotalTokens
		isEstimated = isEstimated || isGuess
	}
	return usage.WithCache(cache), isEstimated
}

// settle replaces the estimate by the truth, first in our own book and then in Redis.
func (bill *bill) settle(ctx context.Context) {
	var used limits.Amount
	var payer string // the model that the caller pays for
	entry := journal.Entry{Event: journal.Settled, Request: bill.question.ID}
	if len(bill.calls) > 0 {
		model := bill.calls[0].model
		usage, isEstimated := bill.total()
		used, payer = bill.question.amountOf(model, usage), model.Name
		entry.Usage = bill.record(model, usage, isEstimated)
	}
	if bill.isFree {
		used.Requests = 1
	}
	bill.book.Add(entry)

	ctx = context.WithoutCancel(ctx) // the caller may be gone already, and must pay all the same
	if err := bill.limiter.Settle(ctx, bill.admission, used, entry.Usage); err != nil {
		slog.Error("usage is only in our journal", "request_id", bill.question.ID, "error", err)
	}
	for model, part := range bill.parts {
		var usedOfModel limits.Amount
		if model == payer {
			usedOfModel = used
		}
		if err := bill.limiter.Settle(ctx, part, usedOfModel, nil); err != nil { // the record is written already
			slog.Error("a limit of a model has missed a request", "request_id", bill.question.ID, "model", model, "error", err)
		}
	}
}

func (bill *bill) record(model *config.Model, usage chat.Usage, isEstimated bool) []byte {
	key, cache := bill.question.Caller.Key, usage.FromCache()
	countedIn := bill.admission.CountedIn()
	if part := bill.parts[model.Name]; part != nil {
		countedIn = append(countedIn, part.CountedIn()...)
	}
	record, err := json.Marshal(records.Usage{
		Format: records.UsageFormat, RequestID: bill.question.ID, TeamID: key.Team.ID, KeyID: key.ID,
		ModelID: model.ID, PriceID: model.PriceID, InputTokens: usage.PromptTokens, OutputTokens: usage.CompletionTokens,
		CacheRead: cache.Read, CacheWritten: cache.Written,
		Cost: amountOf(model, usage).MicroRupees, IsEstimated: isEstimated, OccurredAt: bill.admission.At.UTC(),
		CountedIn: countedIn, IsCheck: bill.question.isExtra(),
	})
	if err != nil {
		panic(err) // numbers and ids can always be written
	}
	return record
}

// amountOf is what one answer uses. A check that a policy asks for and a copy for a shadow cost money and tokens, but the caller
// has sent no request for them.
func (question Question) amountOf(model *config.Model, usage chat.Usage) limits.Amount {
	amount := amountOf(model, usage)
	if !question.isExtra() {
		amount.Requests = 1
	}
	return amount
}

func amountOf(model *config.Model, usage chat.Usage) limits.Amount {
	cache := usage.FromCache()
	return limits.Amount{
		MicroRupees: model.CallPrice + limits.Cost(
			limits.Tokens{Count: usage.PromptTokens - cache.Read - cache.Written, Price: model.Facts.InputPrice},
			limits.Tokens{Count: cache.Read, Price: model.CacheReadPrice},
			limits.Tokens{Count: cache.Written, Price: model.CacheWritePrice},
			limits.Tokens{Count: usage.CompletionTokens, Price: model.Facts.OutputPrice},
		),
		Tokens: int64(usage.PromptTokens + usage.CompletionTokens),
	}
}
