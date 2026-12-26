package pipeline

import (
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"net/http"
	"reflect"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/limits"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/records"
)

// expensive gives the models a, b and c prices that can be seen in small requests.
func (world *world) expensive() {
	for position := range world.document.Models {
		model := &world.document.Models[position]
		model.PriceID = "price of " + model.Name
		model.InputPrice, model.OutputPrice = int64(position+1)*1_000_000, int64(position+1)*10_000_000
	}
}

func (world *world) onlyRecord() records.Usage {
	world.t.Helper()
	if len(world.limiter.records) != 1 {
		world.t.Fatalf("%d records", len(world.limiter.records))
	}
	var record records.Usage
	if err := json.Unmarshal([]byte(world.limiter.records[0]), &record); err != nil {
		world.t.Fatal(err)
	}
	return record
}

func TestWhatARequestCosts(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.expensive()
		most := 20
		question := world.question("team", "auto").says(strings.Repeat("x", 38)) // with its quotes 40 bytes, so 10 tokens
		question.Request.MaxTokens = &most
		answer, problem := world.ask(question)
		if problem != nil {
			t.Fatal(problem)
		}
		if len(world.limiter.settled) != 0 {
			t.Error("the caller had to wait until it was settled")
		}
		answer.Finish(t.Context())

		// The first model costs 1 and 10 micro-rupees for each token.
		if estimate := world.limiter.estimates[0]; estimate != (limits.Amount{MicroRupees: 210, Tokens: 30, Requests: 1}) {
			t.Errorf("reserved %+v", estimate)
		}
		if settled := world.limiter.settled; len(settled) != 1 || settled[0] != (limits.Amount{MicroRupees: 25, Tokens: 7, Requests: 1}) {
			t.Errorf("settled %+v", settled)
		}
		key := "key of team"
		expected := records.Usage{
			Format: 1, RequestID: "request", TeamID: "team", KeyID: &key, ModelID: "model a", PriceID: "price of a",
			InputTokens: 5, OutputTokens: 2, Cost: 25, OccurredAt: noon,
		}
		if record := world.onlyRecord(); !reflect.DeepEqual(record, expected) {
			t.Errorf("got %+v", record)
		}

		entries := world.book.entries
		if len(entries) != 2 || entries[0].Event != journal.Reserved || entries[1].Event != journal.Settled || string(entries[1].Usage) != world.limiter.records[0] {
			t.Fatalf("the journal says %+v", entries)
		}
		if reserved := string(entries[0].Usage); !strings.Contains(reserved, `"cost_micro_inr":210`) || !strings.Contains(reserved, `"is_estimated":true`) {
			t.Errorf("the journal says %s", reserved)
		}
	})
}

// A picture of 5 MB has as many letters as a library. No model reads more than its window.
func TestAnEstimateIsNeverMoreThanAModelCanRead(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		most := 1_000_000
		question := world.question("team", "auto").says(strings.Repeat("x", 100_000))
		question.Request.MaxTokens = &most
		world.ask(question)
		if tokens := world.limiter.estimates[0].Tokens; tokens != 2000 { // 1,000 for each direction
			t.Errorf("%d tokens were reserved", tokens)
		}
	})
}

func TestWhoPaysWhenItGoesWrong(t *testing.T) {
	count := func(input, output int) *chat.Usage {
		return &chat.Usage{PromptTokens: input, CompletionTokens: output, TotalTokens: input + output}
	}
	cases := []struct {
		name        string
		a, b, c     behaviour
		isStream    bool
		leavesAfter int // pieces. 0: stays
		expected    *chat.Usage
		model       string
		isEstimated bool
	}{
		{"another model answers", fails(providers.TooSlow), answers, answers, false, 0, count(5, 2), "model b", false},
		{"the first one broke off, and the caller saw nothing of it", behaviour{breaksOff: true}, answers, answers, false, 0, count(5, 2), "model b", false},
		{"nobody answers", fails(providers.TooSlow), fails(providers.TooSlow), fails(providers.TooSlow), false, 0, nil, "", false},
		{"everybody breaks off", behaviour{breaksOff: true}, behaviour{breaksOff: true}, behaviour{breaksOff: true}, false, 0, nil, "", false},
		{"a stream breaks off after \"It is \"", behaviour{breaksOff: true}, answers, answers, true, 0, count(5, 2), "model a", true},
		{"the caller leaves after \"It is on \"", answers, answers, answers, true, 3, count(5, 3), "model a", true},
		{"the provider does not count", behaviour{usage: &chat.Usage{}}, answers, answers, false, 0, count(5, 5), "model a", true},
		{"the same as a stream", behaviour{usage: &chat.Usage{}}, answers, answers, true, 0, count(5, 5), "model a", true},
		{"the provider counts below zero", behaviour{usage: count(5, -1000)}, answers, answers, false, 0, count(5, 5), "model a", true},
		{"the provider's count is absurd", behaviour{usage: count(5, 1<<60)}, answers, answers, true, 0, count(5, 5), "model a", true},
		{"a tool is called, and not counted", behaviour{calls: `{"id": 12345}`, usage: &chat.Usage{}}, answers, answers, false, 0, count(5, 5), "model a", true},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				world := newWorld(t)
				world.expensive()
				world.says("a", testCase.a)
				world.says("b", testCase.b)
				world.says("c", testCase.c)
				ctx, leave := context.WithCancel(t.Context())
				defer leave()
				question := world.question("team", "auto").says("Where is my order?") // 20 bytes with quotes
				question.Request.Stream = testCase.isStream
				answer, problem := world.pipeline.Ask(ctx, question)
				if problem == nil {
					usage := &chat.Usage{}
					if answer.Whole != nil {
						usage = &answer.Whole.Usage
					}
					for pieces := 1; answer.Stream != nil; pieces++ {
						chunk, err := answer.Stream.Next()
						if chunk.Usage != nil {
							usage = chunk.Usage
						}
						if err != nil {
							break
						}
						if pieces == testCase.leavesAfter {
							leave()
							break
						}
					}
					if answer.Stream != nil {
						answer.Stream.Close()
					}
					answer.Finish(ctx)
					if !testCase.isEstimated || answer.Whole != nil {
						if usage.TotalTokens != testCase.expected.TotalTokens {
							t.Errorf("the caller sees %+v", usage)
						}
					}
				}

				if len(world.limiter.settled) != 1 || len(world.book.entries) != 2 {
					t.Fatalf("settled %d times, %d entries in the journal", len(world.limiter.settled), len(world.book.entries))
				}
				if testCase.expected == nil {
					if world.limiter.settled[0] != (limits.Amount{}) || world.limiter.records[0] != "" || world.book.entries[1].Usage != nil {
						t.Errorf("somebody pays %+v", world.limiter.settled[0])
					}
					return
				}
				record := world.onlyRecord()
				if record.InputTokens != testCase.expected.PromptTokens || record.OutputTokens != testCase.expected.CompletionTokens ||
					record.ModelID != testCase.model || record.IsEstimated != testCase.isEstimated {
					t.Errorf("got %+v", record)
				}
			})
		})
	}
}

func TestWhichCountsOfAProviderAreBelieved(t *testing.T) {
	for count, isBelieved := range map[[2]int]bool{ // of the question and of the answer
		{1, 0}: true, {mostTokens, mostTokens}: true,
		{0, 5}: false, {-1, 5}: false, {5, -1}: false, {mostTokens + 1, 5}: false, {5, mostTokens + 1}: false,
	} {
		if canBeTrue(&chat.Usage{PromptTokens: count[0], CompletionTokens: count[1]}) != isBelieved {
			t.Errorf("%v: expected %v", count, isBelieved)
		}
	}
}

func TestACallerWhoLeavesDuringAWholeAnswerPaysForItsBeginning(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.expensive()
		stream := &pretendStream{all: world.providers, words: []string{"It ", "is "}}
		ctx, leave := context.WithCancel(t.Context())
		stream.ctx = ctx
		stream.beforeWord = func(number int) {
			if number == 2 {
				leave()
			}
		}
		world.says("a", behaviour{stream: stream})
		if _, problem := world.pipeline.Ask(ctx, world.question("team", "auto")); problem != callerLeft {
			t.Fatalf("got %v", problem)
		}
		if record := world.onlyRecord(); !record.IsEstimated || record.OutputTokens != 1 {
			t.Errorf("got %+v", record)
		}
	})
}

func TestTheLimitsRefuse(t *testing.T) {
	money, tokens := int64(500_250_000), int64(7000)
	perMinute := 60
	cases := []struct {
		refusal limits.Refusal
		code    string
		message string
	}{
		{limits.Refusal{Reason: limits.TooManyRequests, RetryAfter: 3 * time.Second}, chat.CodeRateLimitExceeded, "This API key may send 60 requests a minute."},
		{limits.Refusal{Reason: limits.NoMoneyLeft, Period: config.PerDay, RetryAfter: time.Hour}, chat.CodeBudgetExceeded, "Your team has used up its budget of ₹500.25 for today. The next one begins at midnight in India."},
		{limits.Refusal{Reason: limits.NoTokensLeft, Period: config.PerMonth, RetryAfter: time.Hour}, chat.CodeBudgetExceeded, "Your team has used up its budget of 7000 tokens for this month. The next one begins on the 1st."},
		{limits.Refusal{Reason: limits.NoMoneyLeft, Period: config.PerTeam}, chat.CodeBudgetExceeded, "Your team has used up its budget of ₹0. It does not begin anew."},
		{limits.Refusal{Reason: limits.NoMoneyLeft, Period: config.PerDay, IsShared: true, RetryAfter: time.Hour}, chat.CodeBudgetExceeded, "All test teams together have used up what they may spend today. The budget of your own team is not the reason."},
	}
	for _, testCase := range cases {
		world := newWorld(t)
		nothing := int64(0)
		world.document.Teams[0].Budgets = []config.BudgetDocument{
			{Period: "day", MicroRupees: &money}, {Period: "month", MicroRupees: &money, Tokens: &tokens}, {Period: "total", MicroRupees: &nothing},
		}
		world.document.Keys[0].RPMLimit = &perMinute
		world.limiter.refusal = &testCase.refusal
		answer, problem := world.ask(world.question("team", "auto"))
		if problem == nil || problem.Status != http.StatusTooManyRequests || problem.Code != testCase.code || problem.Message != testCase.message || problem.RetryAfter != testCase.refusal.RetryAfter {
			t.Errorf("got %+v", problem)
		}
		if isRate := testCase.code == chat.CodeRateLimitExceeded; *answer.PerMinute != 60 || isRate != (answer.PlacesLeft != nil) || isRate && *answer.PlacesLeft != 0 {
			t.Errorf("places left: %v", answer.PlacesLeft)
		}
		if len(world.providers.asked) != 0 || len(world.book.entries) != 0 || len(world.limiter.settled) != 0 {
			t.Error("a refused request left something behind")
		}
	}
}

func TestARefusalForAPerson(t *testing.T) {
	perMinute := 60
	problem := explainRefusal(&limits.Refusal{Reason: limits.TooManyRequests}, &config.Key{PerMinute: &perMinute})
	if problem.Message != "You may send 60 requests a minute." {
		t.Errorf("somebody without a key hears %q", problem.Message)
	}
}

func TestWithoutLimitsNobodyIsAnswered(t *testing.T) {
	world := newWorld(t)
	world.limiter.isDown = true
	if _, problem := world.ask(world.question("team", "auto")); problem == nil || problem.Code != chat.CodeServiceUnavailable || problem.RetryAfter != time.Second {
		t.Errorf("got %+v", problem)
	}
	if len(world.providers.asked) != 0 {
		t.Error("a provider was asked")
	}
}

func TestWhatAModelThinksIsPaidToo(t *testing.T) {
	meter := meter{model: &config.Model{}}
	meter.watch(&chat.Chunk{Choices: []chat.ChunkChoice{{Delta: chat.Delta{Reasoning: "12345678"}}}})
	if used, isEstimated := meter.used(); used.CompletionTokens != 2 || !isEstimated {
		t.Errorf("got %+v", used)
	}
}

func TestEveryPieceOfAnAnswerIsCounted(t *testing.T) {
	meter, word := meter{model: &config.Model{}}, "1234"
	call := chat.ToolCall{Function: chat.CalledFunction{Name: "find", Arguments: `{"a":12}`}}
	for range 2 {
		meter.watch(&chat.Chunk{Choices: []chat.ChunkChoice{{Delta: chat.Delta{Content: &word, Reasoning: "12345678", ToolCalls: []chat.ToolCall{call, call}}}}})
	}
	if expected := 2 * (4 + 8 + 2*(4+8)); meter.answerBytes != expected {
		t.Errorf("counted %d of %d bytes", meter.answerBytes, expected)
	}
}

func TestTokensFromTheProvidersCacheHaveTheirOwnPrice(t *testing.T) {
	model := &config.Model{CacheReadPrice: 100_000, CacheWritePrice: 1_250_000}
	model.Facts.InputPrice, model.Facts.OutputPrice = 1_000_000, 5_000_000
	for name, testCase := range map[string]struct {
		details string
		cost    int64
	}{
		"nothing from the cache":   {``, 1000 + 50},
		"read again":               {`{"prompt_tokens_details":{"cached_tokens":900}}`, 100 + 90 + 50},
		"read and written":         {`{"prompt_tokens_details":{"cached_tokens":500,"cache_write_tokens":400}}`, 100 + 50 + 500 + 50},
		"more than the question":   {`{"prompt_tokens_details":{"cached_tokens":1001}}`, 1000 + 50},
		"together more than it":    {`{"prompt_tokens_details":{"cached_tokens":600,"cache_write_tokens":600}}`, 1000 + 50},
		"less than nothing":        {`{"prompt_tokens_details":{"cached_tokens":-5}}`, 1000 + 50},
		"no number":                {`{"prompt_tokens_details":{"cached_tokens":"many"}}`, 1000 + 50},
		"details without a number": {`{"prompt_tokens_details":null}`, 1000 + 50},
	} {
		usage := chat.Usage{PromptTokens: 1000, CompletionTokens: 10, Unknown: jsontext.Value(testCase.details)}
		if cost := amountOf(model, usage).MicroRupees; cost != testCase.cost {
			t.Errorf("%s: costs %d and not %d", name, cost, testCase.cost)
		}
	}
}

func TestTheCacheIsAddedUpOverAllCalls(t *testing.T) {
	told := (chat.Usage{PromptTokens: 10}).WithCache(chat.CacheDetails{Read: 3, Written: 4})
	usage, _ := (&bill{calls: []*meter{{told: &told}, {told: &told}}}).total()
	if cache := usage.FromCache(); cache != (chat.CacheDetails{Read: 6, Written: 8}) {
		t.Errorf("got %+v", cache)
	}
}

func TestOneGuessMakesTheSumAGuess(t *testing.T) {
	counted, guessed := &meter{told: &chat.Usage{PromptTokens: 1, CompletionTokens: 2, TotalTokens: 3}}, &meter{model: &config.Model{}, answerBytes: 4}
	for _, testCase := range []struct {
		calls    []*meter
		isAGuess bool
	}{{[]*meter{counted, counted}, false}, {[]*meter{counted, guessed}, true}, {[]*meter{guessed, counted}, true}} {
		usage, isEstimated := (&bill{calls: testCase.calls}).total()
		if isEstimated != testCase.isAGuess || usage.TotalTokens < 4 {
			t.Errorf("got %+v, estimated: %t", usage, isEstimated)
		}
	}
}

func TestUsageThatRedisDoesNotTakeIsInTheJournal(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil {
			t.Fatal(problem)
		}
		world.limiter.isDown = true
		log := readLog(t)
		answer.Finish(t.Context())
		if !strings.Contains(log.String(), "only in our journal") {
			t.Errorf("the log says %s", log)
		}
		if len(world.book.entries) != 2 || world.book.entries[1].Usage == nil {
			t.Errorf("the journal says %+v", world.book.entries)
		}
	})
}

// A provider may write down the whole question for later, and that can cost more than reading it. So that much is reserved.
func TestTheDearestCaseIsReserved(t *testing.T) {
	question := chat.Request{Messages: []chat.Message{say("user", strings.Repeat("word ", 100))}, MaxTokens: new(10)}
	for writing, isDearer := range map[int64]bool{0: false, 900_000: false, 1_000_000: false, 1_250_000: true} {
		model := &config.Model{CacheWritePrice: writing}
		model.Facts.InputPrice, model.Facts.OutputPrice, model.Facts.ContextWindow = 1_000_000, 1_000_000, 100_000
		expected := expectedUsage(Question{Request: question}, choice{model: model})
		written := expected.FromCache().Written
		if isDearer && written != expected.PromptTokens || !isDearer && written != 0 {
			t.Errorf("writing for %d: %d of %d tokens are reserved for it", writing, written, expected.PromptTokens)
		}
	}
}
