package limits

import (
	"context"
	"fmt"
	"sync"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/config"
)

// keptDesk has a keeper in front. Redis goes away and comes back as the test wants.
type keptDesk struct {
	*desk
	keeper *Keeper
}

func newKeptDesk(t *testing.T, gateways int) *keptDesk {
	t.Helper()
	desk := newDesk(t)
	return &keptDesk{desk: desk, keeper: NewKeeper(desk.Limits, gateways)}
}

func (desk *keptDesk) redisIsDown(isDown bool) {
	if isDown {
		desk.redis.SetError("LOADING Redis is loading the dataset in memory") // it answers, and cannot do anything
		return
	}
	desk.redis.SetError("")
}

func (desk *keptDesk) ask(key *config.Key, estimate Amount) (*Admission, *Refusal, error) {
	desk.number++
	return desk.keeper.Admit(context.Background(), desk.asks(key, fmt.Sprint("request ", desk.number), estimate))
}

func (desk *keptDesk) mustAsk(key *config.Key, estimate Amount) *Admission {
	desk.t.Helper()
	admission, refusal, err := desk.ask(key, estimate)
	if admission == nil {
		desk.t.Fatalf("not admitted: %+v, %v", refusal, err)
	}
	return admission
}

func (desk *keptDesk) mustSettle(admission *Admission, used Amount) {
	desk.t.Helper()
	if err := desk.keeper.Settle(context.Background(), admission, used, []byte(`{}`)); err != nil {
		desk.t.Fatal(err)
	}
}

func total(rupees int64) config.Budget {
	return config.Budget{Period: config.PerTeam, MicroRupees: pointer(rupees * rupee)}
}

func TestAnOutageCostsNobodyAnAnswerAndLosesNoMoney(t *testing.T) {
	desk := newKeptDesk(t, 2)
	key := keyOf(teamWith(total(100)))
	before := desk.mustAsk(key, Amount{MicroRupees: 9, Tokens: 9})

	desk.redisIsDown(true)
	desk.mustSettle(before, Amount{MicroRupees: 5, Tokens: 1})
	during := desk.mustAsk(key, Amount{MicroRupees: 9, Tokens: 9})
	desk.mustSettle(during, Amount{MicroRupees: 6, Tokens: 2})
	desk.keeper.tryToReturn(context.Background())
	if !desk.keeper.isAlone() {
		t.Fatal("the outage ended while Redis was down")
	}

	desk.redisIsDown(false)
	after := desk.mustAsk(key, Amount{}) // still alone, until somebody has looked
	if len(desk.records()) != 0 {
		t.Error("Redis was asked during the outage")
	}
	desk.keeper.tryToReturn(context.Background())
	if desk.keeper.isAlone() {
		t.Fatal("the outage did not end")
	}
	desk.mustSettle(after, Amount{MicroRupees: 7, Tokens: 3})
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"18", "0", "6", "0"} {
		t.Errorf("counted %v", counted)
	}
	if records := desk.records(); len(records) != 3 {
		t.Errorf("%d records reached the ledger", len(records))
	}
}

func TestATeamMaySpendAHundredthWhileRedisIsAway(t *testing.T) {
	money, tokens := total(100), config.Budget{Period: config.PerDay, Tokens: pointer(int64(1000))}
	for _, testCase := range []struct {
		name   string
		budget config.Budget
		step   Amount // ten of them are the allowance
	}{
		{"money", money, Amount{MicroRupees: rupee / 10}},
		{"tokens", tokens, Amount{Tokens: 1}},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			desk := newKeptDesk(t, 1)
			desk.redisIsDown(true)
			key := keyOf(teamWith(testCase.budget))
			var last *Admission
			for range 10 {
				last = desk.mustAsk(key, testCase.step)
			}
			if _, refusal, err := desk.ask(key, testCase.step); refusal != nil || err != errNoneLeft {
				t.Errorf("after the allowance: %+v, %v", refusal, err)
			}
			desk.mustSettle(last, Amount{}) // it cost nothing, so there is room again
			desk.mustAsk(key, testCase.step)
			if _, _, err := desk.ask(keyOf(&config.Team{ID: "another", Budgets: key.Team.Budgets}), testCase.step); err != nil {
				t.Errorf("another team: %v", err)
			}
		})
	}
}

func TestATeamWithoutABudgetHasNoneInAnOutageEither(t *testing.T) {
	desk := newKeptDesk(t, 1)
	desk.redisIsDown(true)
	for range 20 {
		desk.mustAsk(keyOf(teamWith()), Amount{MicroRupees: 1000 * rupee})
	}
}

func TestAnEmptyBudgetStaysEmptyInAnOutage(t *testing.T) {
	for _, testCase := range []struct {
		name   string
		period config.Period
		ends   time.Duration
	}{{"a day", config.PerDay, 12 * time.Hour}, {"for ever", config.PerTeam, 0}} {
		t.Run(testCase.name, func(t *testing.T) {
			desk := newKeptDesk(t, 1)
			key := keyOf(teamWith(config.Budget{Period: testCase.period, MicroRupees: pointer(int64(100))}))
			desk.mustSettle(desk.mustAsk(key, Amount{}), Amount{MicroRupees: 100})
			if _, refusal, _ := desk.ask(key, Amount{}); refusal == nil {
				t.Fatal("the budget is not empty")
			}

			desk.redisIsDown(true)
			desk.wait(time.Minute)
			expected := max(testCase.ends-time.Minute, 0)
			_, refusal, err := desk.ask(key, Amount{})
			if err != nil || refusal == nil || refusal.Reason != NoMoneyLeft || refusal.Period != testCase.period || refusal.RetryAfter != expected {
				t.Fatalf("got %+v and %v", refusal, err)
			}

			// Redis comes back, and somebody has raised the budget.
			desk.redisIsDown(false)
			desk.keeper.tryToReturn(context.Background())
			key.Team.Budgets[0].MicroRupees = pointer(int64(1_000_000))
			desk.mustAsk(key, Amount{})
			desk.redisIsDown(true)
			desk.mustAsk(key, Amount{})
		})
	}
}

func TestAnEmptyDayIsForgottenAtMidnight(t *testing.T) {
	desk := newKeptDesk(t, 1)
	empty := keyOf(&config.Team{ID: "empty", Budgets: []config.Budget{{Period: config.PerDay, Tokens: pointer(int64(100))}}})
	desk.mustSettle(desk.mustAsk(empty, Amount{}), Amount{Tokens: 100})
	if _, refusal, _ := desk.ask(empty, Amount{}); refusal == nil {
		t.Fatal("the budget is not empty")
	}
	desk.wait(12*time.Hour - time.Second)
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if len(desk.keeper.usedUp) != 1 {
		t.Error("it was forgotten a second before midnight")
	}
	desk.wait(time.Second)
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if len(desk.keeper.usedUp) != 0 {
		t.Error("it is kept in memory for ever")
	}
}

func TestABudgetOfNothingNeedsNoRedis(t *testing.T) {
	desk := newKeptDesk(t, 1)
	desk.redisIsDown(true)
	nothing := pointer(int64(0))
	for _, testCase := range []struct {
		budget config.Budget
		reason Reason
	}{{config.Budget{Period: config.PerTeam, MicroRupees: nothing}, NoMoneyLeft}, {config.Budget{Period: config.PerTeam, Tokens: nothing}, NoTokensLeft}} {
		if _, refusal, err := desk.ask(keyOf(teamWith(testCase.budget)), Amount{}); err != nil || refusal == nil || refusal.Reason != testCase.reason || refusal.Period != config.PerTeam {
			t.Errorf("got %+v and %v", refusal, err)
		}
	}
}

func TestEachGatewayTakesItsShareOfTheMinute(t *testing.T) {
	for _, testCase := range []struct{ limit, gateways, share int }{{6, 2, 3}, {7, 3, 2}, {1, 4, 1}} {
		desk := newKeptDesk(t, testCase.gateways)
		desk.redisIsDown(true)
		key := keyOf(teamWith())
		key.PerMinute = &testCase.limit
		for number := range testCase.share {
			if admission := desk.mustAsk(key, Amount{}); *admission.PlacesLeft != testCase.share-number-1 {
				t.Errorf("places left: %d", *admission.PlacesLeft)
			}
			desk.wait(time.Second)
		}
		_, refusal, _ := desk.ask(key, Amount{})
		expected := time.Minute - time.Duration(testCase.share)*time.Second
		if refusal == nil || refusal.Reason != TooManyRequests || refusal.RetryAfter != expected {
			t.Fatalf("%+v: got %+v", testCase, refusal)
		}
		desk.wait(expected)
		desk.mustAsk(key, Amount{})
	}
}

func TestAfterFifteenMinutesAGatewayGivesUp(t *testing.T) {
	desk := newKeptDesk(t, 1)
	desk.redisIsDown(true)
	desk.mustAsk(keyOf(teamWith()), Amount{})
	desk.wait(longestOutage - time.Second)
	desk.mustAsk(keyOf(teamWith()), Amount{})
	desk.wait(time.Second)
	if _, refusal, err := desk.ask(keyOf(teamWith()), Amount{}); refusal != nil || err != errTooLong {
		t.Errorf("got %+v and %v", refusal, err)
	}
	desk.redisIsDown(false)
	desk.keeper.tryToReturn(context.Background())
	desk.mustAsk(keyOf(teamWith()), Amount{})
}

func TestACallerWhoLeavesIsNoOutage(t *testing.T) {
	desk := newKeptDesk(t, 1)
	ctx, leave := context.WithCancel(context.Background())
	leave()
	if _, _, err := desk.keeper.Admit(ctx, Ask{Key: keyOf(teamWith()), Request: "x"}); err == nil || desk.keeper.isAlone() {
		t.Errorf("got %v; alone: %t", err, desk.keeper.isAlone())
	}
}

// lateRedis does its work, but some of its answers come too late.
type lateRedis struct {
	Client
	lock  sync.Mutex // usage is handed in by many at once
	late  int        // how many of the next answers
	asked int
	then  func() // happens after each late answer
}

func (late *lateRedis) EvalSha(ctx context.Context, script string, keys []string, values ...any) *redis.Cmd {
	answer := late.Client.EvalSha(ctx, script, keys, values...)
	late.lock.Lock()
	defer late.lock.Unlock()
	late.asked++
	if late.late > 0 {
		late.late--
		answer.SetErr(fmt.Errorf("read tcp: %w", context.DeadlineExceeded))
		if late.then != nil {
			late.then()
		}
	}
	return answer
}

func newLateDesk(t *testing.T) (*keptDesk, *lateRedis) {
	t.Helper()
	desk := newKeptDesk(t, 1)
	desk.mustSettle(desk.mustAsk(keyOf(teamWith()), Amount{}), Amount{}) // so that Redis knows both scripts
	late := &lateRedis{Client: desk.client}
	desk.Limits.client = late
	return desk, late
}

func TestALateAnswerIsNoOutage(t *testing.T) {
	desk, redis := newLateDesk(t)
	redis.late = mostAsks - 1
	key := keyOf(teamWith())
	key.PerMinute = pointer(10)
	admission := desk.mustAsk(key, Amount{MicroRupees: 9, Tokens: 9})
	if desk.keeper.isAlone() || redis.asked != mostAsks {
		t.Errorf("asked %d times; alone: %t", redis.asked, desk.keeper.isAlone())
	}
	// Redis has worked every time. All the same, the request has one place and one reservation.
	if counted := desk.counted("tomato:bud:{team}:total"); *admission.PlacesLeft != 9 || counted != [4]string{"0", "9", "0", "9"} {
		t.Errorf("%d places left, counted %v", *admission.PlacesLeft, counted)
	}
}

func TestARedisThatIsLateForEverybodyIsAway(t *testing.T) {
	desk, redis := newLateDesk(t)
	redis.late = 1000
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if !desk.keeper.isAlone() || redis.asked != mostAsks {
		t.Errorf("asked %d times; alone: %t", redis.asked, desk.keeper.isAlone())
	}
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if redis.asked != mostAsks {
		t.Error("the next request had to wait for Redis too")
	}
}

// The pretended lateness above is only as good as this: a real connection must give an error that we recognise.
func TestARealRedisThatSaysNothingIsAwayAfterFiveAsks(t *testing.T) {
	keeper := NewKeeper(New(connectToSilence(t), 0), 1)
	begin := time.Now()
	if admission, _, err := keeper.Admit(t.Context(), Ask{Key: keyOf(teamWith()), Request: "x"}); admission == nil {
		t.Fatal(err)
	}
	if took := time.Since(begin); !keeper.isAlone() || took < (mostAsks-1)*longestWait || took > 3*time.Second {
		t.Errorf("alone: %t, after %s", keeper.isAlone(), took)
	}
}

func TestRealSilenceWhileSettlingIsNoOutage(t *testing.T) {
	keeper := NewKeeper(New(connectToSilence(t), 0), 1)
	if err := keeper.Settle(t.Context(), &Admission{}, Amount{}, nil); err != nil || keeper.isAlone() || !keeper.isAnyWaiting() {
		t.Errorf("got %v; alone: %t, waiting: %t", err, keeper.isAlone(), keeper.isAnyWaiting())
	}
}

func TestOneUnluckyRequestIsNoOutageForTheOthers(t *testing.T) {
	desk, redis := newLateDesk(t)
	redis.late = 1000
	redis.then = func() { desk.keeper.answers.Add(1) } // somebody else has got an answer meanwhile
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if desk.keeper.isAlone() {
		t.Error("the gateway counts alone, although Redis answers others")
	}
}

func TestNobodyAsksAgainOnceTheOutageHasBegun(t *testing.T) {
	desk, redis := newLateDesk(t)
	redis.late = 1000
	redis.then = func() { desk.keeper.beginOutage(context.DeadlineExceeded) } // another request was quicker to find out
	desk.mustAsk(keyOf(teamWith()), Amount{})
	if redis.asked != 1 {
		t.Errorf("asked %d times", redis.asked)
	}
}

func TestUsageThatRedisAcceptsTooLateIsCountedOnce(t *testing.T) {
	desk, redis := newLateDesk(t)
	admission := desk.mustAsk(keyOf(teamWith()), Amount{MicroRupees: 9, Tokens: 9})
	redis.late = 1
	desk.mustSettle(admission, Amount{MicroRupees: 5, Tokens: 1})
	if desk.keeper.isAlone() || !desk.keeper.isAnyWaiting() {
		t.Fatalf("alone: %t, waiting: %t", desk.keeper.isAlone(), desk.keeper.isAnyWaiting())
	}
	desk.keeper.tryToReturn(context.Background())
	if desk.keeper.isAnyWaiting() {
		t.Error("the usage still waits")
	}
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"5", "0", "1", "0"} {
		t.Errorf("counted %v", counted)
	}
	if records := desk.records(); len(records) != 2 { // the other one is of newLateDesk
		t.Errorf("%d records reached the ledger", len(records))
	}
}

func TestKeepHandsInWhatWaitsWithoutAnOutage(t *testing.T) {
	desk, redis := newLateDesk(t)
	admission := desk.mustAsk(keyOf(teamWith()), Amount{})
	redis.late = 1
	desk.mustSettle(admission, Amount{MicroRupees: 1})
	ctx, stop := context.WithCancel(context.Background())
	stopped := make(chan struct{})
	go func() {
		desk.keeper.Keep(ctx)
		close(stopped)
	}()
	for range 500 {
		if !desk.keeper.isAnyWaiting() {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if desk.keeper.isAnyWaiting() {
		t.Error("nobody handed the usage in")
	}
	stop()
	<-stopped
}

func TestUsageWaitsUntilRedisHasTakenAllOfIt(t *testing.T) {
	desk := newKeptDesk(t, 1)
	desk.redisIsDown(true)
	for range 3 {
		desk.mustSettle(desk.mustAsk(keyOf(teamWith()), Amount{}), Amount{MicroRupees: 1})
	}
	// Redis takes one and goes away again.
	desk.redisIsDown(false)
	first := desk.keeper.waiting[0]
	if err := desk.Settle(context.Background(), first.admission, first.used, first.record); err != nil {
		t.Fatal(err)
	}
	desk.keeper.tryToReturn(context.Background()) // the first one comes a second time
	if counted := desk.counted("tomato:bud:{team}:total"); counted[0] != "3" || desk.keeper.isAlone() || desk.keeper.waiting != nil {
		t.Errorf("counted %v", counted)
	}
}

// A gateway with much to do gets new usage while it hands in the old one. It must be quicker than that.
func TestALongLineIsHandedInDuringTheLoad(t *testing.T) {
	desk, redis := newLateDesk(t)
	desk.redisIsDown(true)
	const settled = 3*handedInTogether + 1
	for range settled {
		desk.mustSettle(desk.mustAsk(keyOf(teamWith()), Amount{}), Amount{MicroRupees: 1})
	}
	desk.redisIsDown(false)
	redis.late = 10 // these ten go back into the line and come again
	desk.keeper.tryToReturn(context.Background())
	if counted := desk.counted("tomato:bud:{team}:total"); counted[0] != fmt.Sprint(settled) || desk.keeper.isAlone() || desk.keeper.isAnyWaiting() {
		t.Errorf("counted %v; alone: %t", counted, desk.keeper.isAlone())
	}
}

func TestARedisThatTakesNothingIsNotAskedForEver(t *testing.T) {
	desk, redis := newLateDesk(t)
	desk.redisIsDown(true)
	for range handedInTogether + 1 {
		desk.mustSettle(desk.mustAsk(keyOf(teamWith()), Amount{}), Amount{})
	}
	desk.redisIsDown(false)
	redis.late, redis.asked = 1_000_000, 0
	desk.keeper.tryToReturn(context.Background())
	if redis.asked != handedInTogether || len(desk.keeper.waiting) != handedInTogether+1 || !desk.keeper.isAlone() {
		t.Errorf("asked %d times, %d wait, alone: %t", redis.asked, len(desk.keeper.waiting), desk.keeper.isAlone())
	}
}

func TestAFullLineIsReported(t *testing.T) {
	desk := newKeptDesk(t, 1)
	desk.redisIsDown(true)
	admission := desk.mustAsk(keyOf(teamWith()), Amount{})
	desk.keeper.waiting = make([]settlement, mostWaiting-1)
	desk.mustSettle(admission, Amount{})
	if err := desk.keeper.Settle(context.Background(), admission, Amount{}, nil); err == nil || len(desk.keeper.waiting) != mostWaiting {
		t.Errorf("got %v with %d waiting", err, len(desk.keeper.waiting))
	}
}

func TestKeepLooksForRedis(t *testing.T) {
	desk := newKeptDesk(t, 1)
	ctx, stop := context.WithCancel(context.Background())
	stopped := make(chan struct{})
	go func() {
		desk.keeper.Keep(ctx)
		close(stopped)
	}()
	desk.redisIsDown(true)
	desk.mustSettle(desk.mustAsk(keyOf(teamWith()), Amount{}), Amount{MicroRupees: 1})
	desk.redisIsDown(false)
	for range 500 {
		if !desk.keeper.isAlone() {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if desk.keeper.isAlone() || len(desk.records()) != 1 {
		t.Error("nobody noticed that Redis is back")
	}
	stop()
	<-stopped
}

// A Redis whose memory is full answers, but takes nothing. That is no end of an outage.
func TestARedisThatOnlyReadsIsStillAway(t *testing.T) {
	desk := newKeptDesk(t, 1)
	if desk.Check(context.Background()) != nil || !desk.redis.Exists("tomato:limits:check") {
		t.Error("the check writes nothing")
	}
}

// An evaluation stops at 80 percent of a budget. That says nothing about the people who use the rest.
func TestWhatIsUsedUpForEvaluationsIsNotUsedUpForPeople(t *testing.T) {
	desk := newKeptDesk(t, 1)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, MicroRupees: pointer(int64(1000))}))
	desk.mustSettle(desk.mustAsk(key, Amount{}), Amount{MicroRupees: 850})
	_, refusal, err := desk.keeper.Admit(t.Context(), Ask{Request: "evaluation", Key: key, Estimate: Amount{MicroRupees: 1}, CanWait: true})
	if err != nil || refusal == nil {
		t.Fatalf("got %+v and %v", refusal, err)
	}
	desk.redisIsDown(true)
	desk.mustAsk(key, Amount{})
}
