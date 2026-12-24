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
	Admit(ctx context.Context, key *config.Key, request string, estimate limits.Amount) (*limits.Admission, *limits.Refusal, error)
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
}

// openBill asks whether the request fits into all limits, and reserves what it will probably cost with this model.
func (pipeline *Pipeline) openBill(ctx context.Context, question Question, model *config.Model, answer *Answer) *chat.Error {
	key := question.Caller.Key
	needs := estimateNeeds(question.Request)
	expected := chat.Usage{
		// A picture has millions of letters and few tokens. More than the model can read is never paid for.
		PromptTokens:     min(needs.InputTokens, model.Facts.ContextWindow),
		CompletionTokens: min(needs.OutputTokens, model.Facts.ContextWindow),
	}

	admission, refusal, err := pipeline.limiter.Admit(ctx, key, question.ID, amountOf(model, expected))
	if err != nil {
		slog.Error("a request was refused, because the limits cannot be checked", "request_id", question.ID, "error", err)
		return chat.Unavailable("Limits cannot be checked at the moment. Please try again.", comeBackSoon)
	}
	answer.PerMinute = key.PerMinute
	if refusal != nil {
		if refusal.Reason == limits.TooManyRequests {
			answer.PlacesLeft = new(0)
		}
		return explainRefusal(refusal, key)
	}
	answer.PlacesLeft = admission.PlacesLeft
	answer.bill = &bill{question: question, limiter: pipeline.limiter, book: pipeline.book, admission: admission}
	pipeline.book.Add(journal.Entry{Event: journal.Reserved, Request: question.ID, Usage: answer.bill.record(model, expected, true)})
	return nil
}

// begin starts to count one more call to a provider.
func (bill *bill) begin(model *config.Model, request chat.Request) *meter {
	call := &meter{model: model, questionBytes: bytesOf(request)}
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
	for _, call := range bill.calls {
		used, isGuess := call.used()
		usage.PromptTokens += used.PromptTokens
		usage.CompletionTokens += used.CompletionTokens
		usage.TotalTokens += used.TotalTokens
		isEstimated = isEstimated || isGuess
	}
	return usage, isEstimated
}

// settle replaces the estimate by the truth, first in our own book and then in Redis.
func (bill *bill) settle(ctx context.Context) {
	var used limits.Amount
	entry := journal.Entry{Event: journal.Settled, Request: bill.question.ID}
	if len(bill.calls) > 0 {
		model := bill.calls[0].model
		usage, isEstimated := bill.total()
		used = amountOf(model, usage)
		entry.Usage = bill.record(model, usage, isEstimated)
	}
	bill.book.Add(entry)

	// The caller may be gone already, and must pay all the same. So the end of ctx does not count here.
	if err := bill.limiter.Settle(context.WithoutCancel(ctx), bill.admission, used, entry.Usage); err != nil {
		slog.Error("usage is only in our journal", "request_id", bill.question.ID, "error", err)
	}
}

func (bill *bill) record(model *config.Model, usage chat.Usage, isEstimated bool) []byte {
	key := bill.question.Caller.Key
	record, err := json.Marshal(records.Usage{
		Format: records.UsageFormat, RequestID: bill.question.ID, TeamID: key.Team.ID, KeyID: &key.ID,
		ModelID: model.ID, PriceID: model.PriceID, InputTokens: usage.PromptTokens, OutputTokens: usage.CompletionTokens,
		Cost: amountOf(model, usage).MicroRupees, IsEstimated: isEstimated, OccurredAt: bill.admission.At.UTC(),
	})
	if err != nil {
		panic(err) // numbers and ids can always be written
	}
	return record
}

func amountOf(model *config.Model, usage chat.Usage) limits.Amount {
	return limits.Amount{
		MicroRupees: limits.Cost(usage.PromptTokens, usage.CompletionTokens, model.Facts.InputPrice, model.Facts.OutputPrice),
		Tokens:      int64(usage.PromptTokens + usage.CompletionTokens),
	}
}
