package limits

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"slices"
	"strconv"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
	miniredisserver "github.com/alicebob/miniredis/v2/server"
	"github.com/redis/go-redis/v9"

	"tomato-ai-platform/gateway/internal/config"
)

const rupee = 1_000_000

// noon is on the 24th of December in India.
var noon = time.Date(2026, 12, 24, 12, 0, 0, 0, india)

// desk is a pretend Redis with limits in front of it, and a clock that the test moves.
type desk struct {
	*Limits
	t      *testing.T
	redis  *miniredis.Miniredis
	client *redis.Client
	time   time.Time
	number int                   // of the next request
	limits []config.CountedLimit // that count for each request
}

func (desk *desk) asks(key *config.Key, request string, estimate Amount) Ask {
	return Ask{Request: request, Key: key, Limits: desk.limits, Estimate: estimate}
}

func newDesk(t *testing.T) *desk {
	t.Helper()
	server := miniredis.RunT(t)
	server.Server().SetPreHook(refuseMinusZero)
	// -1: the library tries again at once. Its pauses would be most of the time of these tests.
	client := redis.NewClient(&redis.Options{Addr: server.Addr(), MinRetryBackoff: -1, MaxRetryBackoff: -1, DialerRetryTimeout: time.Millisecond})
	t.Cleanup(func() { _ = client.Close() })
	desk := &desk{Limits: New(client, 1000*rupee), t: t, redis: server, client: client}
	desk.now = func() time.Time { return desk.time }
	desk.Limits.wait = time.Minute // a slow PC must not fail a test that is about something else
	desk.setTime(noon)
	_ = server.Set(Ready, "1")
	return desk
}

// refuseMinusZero does what a real Redis does. This one would take "-0" for a number.
func refuseMinusZero(peer *miniredisserver.Peer, command string, values ...string) bool {
	if command != "HINCRBY" || values[2] != "-0" {
		return false
	}
	peer.WriteError("ERR value is not an integer or out of range")
	return true
}

func (desk *desk) setTime(now time.Time) {
	desk.time = now
	desk.redis.SetTime(now)
}

func (desk *desk) wait(duration time.Duration) {
	desk.setTime(desk.time.Add(duration))
}

func pointer[Value any](value Value) *Value { return &value }

func keyOf(team *config.Team) *config.Key { return &config.Key{CountsAs: "key", Team: team} }

func teamWith(budgets ...config.Budget) *config.Team {
	return &config.Team{ID: "team", Budgets: budgets}
}

func (desk *desk) admit(key *config.Key, estimate Amount) (*Admission, *Refusal) {
	desk.t.Helper()
	desk.number++
	admission, refusal, err := desk.Admit(context.Background(), desk.asks(key, "request "+strconv.Itoa(desk.number), estimate))
	if err != nil {
		desk.t.Fatal(err)
	}
	if (admission == nil) == (refusal == nil) {
		desk.t.Fatalf("got %+v and %+v", admission, refusal)
	}
	return admission, refusal
}

func (desk *desk) mustAdmit(key *config.Key, estimate Amount) *Admission {
	desk.t.Helper()
	admission, refusal := desk.admit(key, estimate)
	if refusal != nil {
		desk.t.Fatalf("request %d was refused: %+v", desk.number, refusal)
	}
	return admission
}

func (desk *desk) settle(admission *Admission, used Amount) {
	desk.t.Helper()
	if err := desk.Settle(context.Background(), admission, used, []byte(`{"request":"`+admission.request+`"}`)); err != nil {
		desk.t.Fatal(err)
	}
}

// counted returns what Redis has under a counter: spent, reserved, spent tokens, reserved tokens.
func (desk *desk) counted(key string) [4]string {
	var values [4]string
	for position, field := range []string{"spent", "reserved", "spent_tokens", "reserved_tokens"} {
		values[position] = desk.redis.HGet(key, field)
	}
	return values
}

// Requests per minute

func TestExactlyAsManyRequestsAsAllowed(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(3)

	for _, expected := range []int{2, 1, 0} {
		if admission := desk.mustAdmit(key, Amount{}); admission.PlacesLeft == nil || *admission.PlacesLeft != expected {
			t.Errorf("places left: %v, not %d", admission.PlacesLeft, expected)
		}
		desk.wait(10 * time.Second)
	}
	// 30 seconds after the first one. It leaves in 30 more.
	_, refusal := desk.admit(key, Amount{})
	if refusal == nil || refusal.Reason != TooManyRequests || refusal.RetryAfter != 30*time.Second {
		t.Fatalf("got %+v", refusal)
	}
}

func TestTheMinuteMovesWithTheRequests(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(2)
	desk.mustAdmit(key, Amount{})
	desk.wait(59 * time.Second)
	desk.mustAdmit(key, Amount{})

	desk.wait(time.Second - time.Microsecond)
	if _, refusal := desk.admit(key, Amount{}); refusal == nil {
		t.Error("a third request came within 60 seconds")
	}
	desk.wait(time.Microsecond) // now the first one is 60 seconds old, and the refused one was not counted
	desk.mustAdmit(key, Amount{})
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.RetryAfter != 59*time.Second {
		t.Errorf("got %+v", refusal)
	}
}

func TestALimitThatWasLowered(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(4)
	for range 4 {
		desk.mustAdmit(key, Amount{})
		desk.wait(10 * time.Second)
	}
	key.PerMinute = pointer(2)
	// They came at 0, 10, 20 and 30, and now it is 40. Below two are left when the third one leaves, at 80.
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.RetryAfter != 40*time.Second {
		t.Errorf("got %+v", refusal)
	}
}

func TestKeysHaveTheirOwnMinute(t *testing.T) {
	desk := newDesk(t)
	team := teamWith()
	first := &config.Key{CountsAs: "first", Team: team, PerMinute: pointer(1)}
	second := &config.Key{CountsAs: "second", Team: team, PerMinute: pointer(1)}
	desk.mustAdmit(first, Amount{})
	desk.mustAdmit(second, Amount{})

	if admission := desk.mustAdmit(keyOf(team), Amount{}); admission.PlacesLeft != nil {
		t.Errorf("a key without a limit has %d places left", *admission.PlacesLeft)
	}
}

// Budgets

func TestAnEstimateHoldsItsPlaceUntilTheRealCostIsKnown(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, MicroRupees: pointer(int64(10 * rupee))}))

	first := desk.mustAdmit(key, Amount{MicroRupees: 9 * rupee, Tokens: 50})
	second := desk.mustAdmit(key, Amount{MicroRupees: 9 * rupee, Tokens: 50}) // 9 of 10 are reserved, so there is room
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.Reason != NoMoneyLeft || refusal.Period != config.PerTeam || refusal.RetryAfter != 0 {
		t.Fatalf("got %+v", refusal)
	}

	desk.settle(first, Amount{MicroRupees: rupee, Tokens: 7})
	desk.settle(second, Amount{MicroRupees: 2 * rupee, Tokens: 8})
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"3000000", "0", "15", "0"} {
		t.Errorf("counted %v", counted)
	}
	desk.mustAdmit(key, Amount{})
}

func TestReservedTokensCountToo(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, Tokens: pointer(int64(100))}))
	first := desk.mustAdmit(key, Amount{Tokens: 100})
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.Reason != NoTokensLeft {
		t.Fatalf("got %+v", refusal)
	}
	desk.settle(first, Amount{Tokens: 99})
	desk.mustAdmit(key, Amount{})
}

func TestTheBorderOfABudget(t *testing.T) {
	for _, testCase := range []struct {
		name    string
		budget  config.Budget
		spent   Amount
		refused Reason
	}{
		{"a rupee short of the limit", config.Budget{MicroRupees: pointer(int64(5))}, Amount{MicroRupees: 4}, ""},
		{"at the limit", config.Budget{MicroRupees: pointer(int64(5))}, Amount{MicroRupees: 5}, NoMoneyLeft},
		{"a token short of the limit", config.Budget{Tokens: pointer(int64(5))}, Amount{MicroRupees: 99, Tokens: 4}, ""},
		{"at the limit of tokens", config.Budget{Tokens: pointer(int64(5))}, Amount{Tokens: 5}, NoTokensLeft},
		{"a budget of nothing", config.Budget{MicroRupees: pointer(int64(0))}, Amount{}, NoMoneyLeft},
		{"no tokens at all", config.Budget{Tokens: pointer(int64(0))}, Amount{}, NoTokensLeft},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			desk := newDesk(t)
			desk.settle(desk.mustAdmit(keyOf(teamWith()), Amount{}), testCase.spent)
			testCase.budget.Period = config.PerTeam
			_, refusal := desk.admit(keyOf(teamWith(testCase.budget)), Amount{MicroRupees: 100, Tokens: 100})
			if testCase.refused == "" && refusal != nil || testCase.refused != "" && (refusal == nil || refusal.Reason != testCase.refused) {
				t.Errorf("got %+v", refusal)
			}
		})
	}
}

func TestWhatCanWaitLeavesRoomForLiveRequests(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, MicroRupees: pointer(int64(100))}))
	desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: 79})
	ask := func(number string, canWait bool) *Refusal {
		_, refusal, err := desk.Admit(t.Context(), Ask{Request: number, Key: key, Estimate: Amount{MicroRupees: 1}, CanWait: canWait})
		if err != nil {
			t.Fatal(err)
		}
		return refusal
	}
	if refusal := ask("first", true); refusal != nil {
		t.Errorf("refused at 79 percent: %+v", refusal)
	}
	if refusal := ask("second", true); refusal == nil || refusal.Reason != NoMoneyLeft {
		t.Errorf("at 80 percent: %+v", refusal)
	}
	if refusal := ask("live", false); refusal != nil {
		t.Errorf("the live request is refused too: %+v", refusal)
	}
}

// The brief: "budgets hold under load". Without the reservation, all fifty would pass.
func TestFiftyRequestsAtOnceCannotOverspend(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, MicroRupees: pointer(int64(10 * rupee))}))
	var admitted atomic.Int64
	var all sync.WaitGroup
	for number := range 50 {
		all.Go(func() {
			admission, _, err := desk.Admit(context.Background(), desk.asks(key, fmt.Sprint("at once ", number), Amount{MicroRupees: 3 * rupee}))
			if err != nil {
				t.Error(err)
			}
			if admission != nil {
				admitted.Add(1)
			}
		})
	}
	all.Wait()
	if admitted.Load() != 4 { // 0, 3, 6 and 9 rupees are below 10
		t.Errorf("%d requests were admitted, not 4", admitted.Load())
	}
}

func TestEachPeriodEndsInIndia(t *testing.T) {
	limit := pointer(int64(rupee))
	for _, testCase := range []struct {
		name     string
		period   config.Period
		now      time.Time
		resetsIn time.Duration
	}{
		{"a day", config.PerDay, noon, 12 * time.Hour},
		{"a day that has begun in India and not in London", config.PerDay, time.Date(2026, 12, 24, 19, 0, 0, 0, time.UTC), 23*time.Hour + 30*time.Minute},
		{"a month, and with it a year", config.PerMonth, noon, 7*24*time.Hour + 12*time.Hour},
		{"for ever", config.PerTeam, noon, 0},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			desk := newDesk(t)
			desk.setTime(testCase.now)
			key := keyOf(teamWith(config.Budget{Period: testCase.period, MicroRupees: limit}))
			desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: rupee})

			_, refusal := desk.admit(key, Amount{})
			if refusal == nil || refusal.Period != testCase.period || refusal.RetryAfter != testCase.resetsIn {
				t.Fatalf("got %+v", refusal)
			}
			if testCase.resetsIn > 0 {
				desk.wait(testCase.resetsIn - time.Second)
				if _, refusal := desk.admit(key, Amount{}); refusal == nil {
					t.Error("the budget began anew too early")
				}
				desk.wait(time.Second)
				desk.mustAdmit(key, Amount{})
			}
		})
	}
}

func TestABudgetSetLaterKnowsWhatWasSpentBefore(t *testing.T) {
	desk := newDesk(t)
	desk.settle(desk.mustAdmit(keyOf(teamWith()), Amount{}), Amount{MicroRupees: 5 * rupee})
	desk.wait(48 * time.Hour)

	limit := pointer(int64(5 * rupee))
	if _, refusal := desk.admit(keyOf(teamWith(config.Budget{Period: config.PerMonth, MicroRupees: limit})), Amount{}); refusal == nil {
		t.Error("the month forgot what was spent two days ago")
	}
	desk.mustAdmit(keyOf(teamWith(config.Budget{Period: config.PerDay, MicroRupees: limit})), Amount{})
}

func TestAnEmptyBudgetIsToldBeforeAFullMinute(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(1)
	desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: rupee})
	key.Team.Budgets = []config.Budget{{Period: config.PerTeam, MicroRupees: pointer(int64(rupee))}}
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.Reason != NoMoneyLeft {
		t.Errorf("got %+v", refusal)
	}
}

func TestARefusedRequestReservesNothing(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(1)
	desk.mustAdmit(key, Amount{MicroRupees: 5, Tokens: 6})
	desk.admit(key, Amount{MicroRupees: 7, Tokens: 8})
	if counted := desk.counted("tomato:bud:{team}:total"); counted[1] != "5" || counted[3] != "6" {
		t.Errorf("counted %v", counted)
	}
}

// The Redis client does this by itself when a connection breaks after the question and before the answer.
func TestARequestThatIsAskedTwiceReservesOnce(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(5)
	for range 2 {
		admission, _, err := desk.Admit(context.Background(), Ask{Key: key, Request: "the same", Estimate: Amount{MicroRupees: 5, Tokens: 6}})
		if err != nil || admission == nil || *admission.PlacesLeft != 4 {
			t.Fatalf("got %+v and %v", admission, err)
		}
	}
	if counted := desk.counted("tomato:bud:{team}:total"); counted[1] != "5" || counted[3] != "6" {
		t.Errorf("counted %v", counted)
	}
}

func TestTeamsCountApartAndTestTeamsAlsoTogether(t *testing.T) {
	desk := newDesk(t)
	spend := func(id string, isTest bool, rupees int64) {
		desk.settle(desk.mustAdmit(keyOf(&config.Team{ID: id, IsTest: isTest}), Amount{}), Amount{MicroRupees: rupees * rupee})
	}
	spend("real", false, 5000)
	spend("test 1", true, 600)
	spend("test 2", true, 400)

	_, refusal := desk.admit(keyOf(&config.Team{ID: "test 3", IsTest: true}), Amount{})
	if refusal == nil || !refusal.IsShared || refusal.Reason != NoMoneyLeft || refusal.RetryAfter != 12*time.Hour {
		t.Errorf("got %+v", refusal)
	}
	desk.mustAdmit(keyOf(&config.Team{ID: "real 2"}), Amount{})
	desk.wait(12 * time.Hour)
	desk.mustAdmit(keyOf(&config.Team{ID: "test 3", IsTest: true}), Amount{})
}

// Settling

func TestAUsageRecordIsHandedOnOnce(t *testing.T) {
	desk := newDesk(t)
	admission := desk.mustAdmit(keyOf(teamWith()), Amount{MicroRupees: 9, Tokens: 9})
	for range 2 { // the second time, the gateway only did not hear that the first one worked
		desk.settle(admission, Amount{MicroRupees: 3, Tokens: 4})
	}
	for _, key := range []string{"tomato:bud:{team}:2026-12-24", "tomato:bud:{team}:2026-12", "tomato:bud:{team}:total"} {
		if counted := desk.counted(key); counted != [4]string{"3", "0", "4", "0"} {
			t.Errorf("%s counted %v", key, counted)
		}
	}
	records := desk.records()
	if len(records) != 1 || !json.Valid([]byte(records[0])) {
		t.Errorf("handed on: %q", records)
	}
}

func (desk *desk) records() []string {
	desk.t.Helper()
	messages, err := desk.client.XRange(context.Background(), UsageRecords, "-", "+").Result()
	if err != nil {
		desk.t.Fatal(err)
	}
	var records []string
	for _, message := range messages {
		records = append(records, message.Values["record"].(string))
	}
	return records
}

func TestARequestThatCostNothingGivesItsReservationBack(t *testing.T) {
	desk := newDesk(t)
	admission := desk.mustAdmit(keyOf(teamWith()), Amount{MicroRupees: 9, Tokens: 9})
	if err := desk.Settle(context.Background(), admission, Amount{}, nil); err != nil {
		t.Fatal(err)
	}
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"0", "0", "0", "0"} {
		t.Errorf("counted %v", counted)
	}
	if records := desk.records(); len(records) != 0 {
		t.Errorf("handed on: %q", records)
	}
}

func TestARequestCountsForTheDayOnWhichItBegan(t *testing.T) {
	desk := newDesk(t)
	desk.setTime(time.Date(2026, 12, 24, 23, 59, 50, 0, india))
	admission := desk.mustAdmit(keyOf(teamWith()), Amount{MicroRupees: 9})
	desk.wait(time.Minute)
	desk.settle(admission, Amount{MicroRupees: 3})
	if counted := desk.counted("tomato:bud:{team}:2026-12-24"); counted[0] != "3" || counted[1] != "0" {
		t.Errorf("counted %v", counted)
	}
	if desk.redis.Exists("tomato:bud:{team}:2026-12-25") {
		t.Error("it was counted for the next day")
	}
}

func TestTheReservationOfACrashedGatewayIsGivenBack(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerTeam, MicroRupees: pointer(int64(10))}))
	lost := desk.mustAdmit(key, Amount{MicroRupees: 10, Tokens: 20})

	desk.wait(reservationLasts - time.Millisecond)
	if _, refusal := desk.admit(key, Amount{}); refusal == nil {
		t.Fatal("it was given back while the request could still run")
	}
	desk.wait(time.Millisecond)
	desk.mustAdmit(key, Amount{MicroRupees: 1, Tokens: 2})
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"", "1", "", "2"} {
		t.Errorf("counted %v", counted)
	}

	// It was only slow, and settles after all. The money is counted, and nothing is given back twice.
	desk.settle(lost, Amount{MicroRupees: 4, Tokens: 5})
	if counted := desk.counted("tomato:bud:{team}:total"); counted != [4]string{"4", "1", "5", "2"} {
		t.Errorf("counted %v", counted)
	}
}

// Redis must not fill up with old teams, days and requests.
// A request may end when Redis has already forgotten the day in which it began. Its counter comes back, and must go again.
func TestACounterThatComesBackIsForgottenToo(t *testing.T) {
	desk := newDesk(t)
	admission := desk.mustAdmit(keyOf(teamWith()), Amount{MicroRupees: 1})
	const day = "tomato:bud:{team}:2026-12-24"
	desk.redis.Del(day)
	desk.settle(admission, Amount{MicroRupees: 1})
	if !desk.redis.Exists(day) {
		t.Fatal("the money of the request was not counted")
	}
	desk.redis.FastForward(37 * time.Hour)
	if desk.redis.Exists(day) {
		t.Error("the counter of this day stays for ever")
	}
}

func TestWhatACrashedGatewayLeavesBehind(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	const day, total = "tomato:bud:{team}:2026-12-24", "tomato:bud:{team}:total"
	desk.mustAdmit(key, Amount{MicroRupees: 1, Requests: 1}) // and then the gateway crashes
	desk.wait(24 * time.Hour)
	desk.redis.Del(day) // Redis has forgotten this day meanwhile

	desk.mustAdmit(key, Amount{})
	if reserved := desk.redis.HGet(total, "reserved_requests"); reserved != "0" {
		t.Errorf("%s requests are still reserved", reserved)
	}
	if desk.redis.Exists(day) {
		t.Error("the counter of the past day came back, and nothing would ever remove it")
	}
}

func TestRedisForgetsWhatIsOver(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(9)
	desk.settle(desk.mustAdmit(key, Amount{MicroRupees: 1}), Amount{MicroRupees: 1})

	left := func(wait time.Duration) []string {
		desk.redis.FastForward(wait)
		return slices.DeleteFunc(desk.redis.Keys(), func(key string) bool { return key == UsageRecords || key == Ready })
	}
	const day, month, total = "tomato:bud:{team}:2026-12-24", "tomato:bud:{team}:2026-12", "tomato:bud:{team}:total"
	if keys := left(2 * time.Hour); !slices.Equal(keys, []string{month, day, total}) {
		t.Errorf("after two hours: %q", keys)
	}
	if keys := left(33 * time.Hour); !slices.Equal(keys, []string{month, day, total}) {
		t.Errorf("a request that began before midnight cannot be settled any more: %q", keys)
	}
	if keys := left(2 * time.Hour); !slices.Equal(keys, []string{month, total}) {
		t.Errorf("after two days: %q", keys)
	}
	if keys := left(8 * 24 * time.Hour); !slices.Equal(keys, []string{total}) {
		t.Errorf("after the month: %q", keys)
	}
}

// Without Redis

func TestWithoutRedisThereIsAnErrorAndNoRefusal(t *testing.T) {
	desk := newDesk(t)
	admission := desk.mustAdmit(keyOf(teamWith()), Amount{})
	desk.redis.Close()

	got, refusal, err := desk.Admit(context.Background(), Ask{Key: keyOf(teamWith()), Request: "x", Estimate: Amount{}})
	if got != nil || refusal != nil || err == nil {
		t.Errorf("got %+v, %+v and %v", got, refusal, err)
	}
	if err := desk.Settle(context.Background(), admission, Amount{}, nil); err == nil {
		t.Error("the usage was not counted, and nobody was told")
	}
}

// connectToSilence connects to a Redis that takes connections and never says a word.
func connectToSilence(t *testing.T) *redis.Client {
	t.Helper()
	silent, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	client := redis.NewClient(&redis.Options{Addr: silent.Addr().String(), ContextTimeoutEnabled: true})
	t.Cleanup(func() {
		_ = client.Close()
		_ = silent.Close()
	})
	return client
}

func TestASilentRedisIsGivenUp(t *testing.T) {
	limits := New(connectToSilence(t), 0)

	begin := time.Now()
	if _, _, err := limits.Admit(context.Background(), Ask{Key: keyOf(teamWith()), Request: "x", Estimate: Amount{}}); err == nil {
		t.Error("it was admitted without an answer")
	}
	if err := limits.Settle(context.Background(), &Admission{}, Amount{}, nil); err == nil {
		t.Error("it was settled without an answer")
	}
	if took := time.Since(begin); took < 150*time.Millisecond || took > 2*time.Second {
		t.Errorf("gave up after %s", took)
	}
}

func TestAnUnknownAnswerIsAnError(t *testing.T) {
	for _, answer := range [][]any{nil, {"admitted"}, {"admitted", "3"}, {"something", int64(1)}} {
		if refusal, err := (&Admission{}).read(answer); err == nil || refusal != nil {
			t.Errorf("%v was understood as %+v", answer, refusal)
		}
	}
}

func TestCost(t *testing.T) {
	for _, testCase := range []struct {
		input, output           int
		inputPrice, outputPrice int64
		expected                int64
	}{
		{1000, 200, 13 * rupee, 52 * rupee, 23_400}, // 13,000 and 10,400: together ₹0.0234
		{0, 0, 13 * rupee, 52 * rupee, 0},
		{1, 0, 499_999, 0, 0},
		{1, 0, 500_000, 0, 1},
		{0, 1, 0, 1_499_999, 1},
		{1_000_000, 1_000_000, 1000 * rupee, 2000 * rupee, 3000 * rupee},
		// The dearest price that the console takes, and the most tokens that we believe a provider.
		{10_000_000, 10_000_000, 100_000 * rupee, 100_000 * rupee, 2_000_000 * rupee},
	} {
		if cost := Cost(Tokens{testCase.input, testCase.inputPrice}, Tokens{testCase.output, testCase.outputPrice}); cost != testCase.expected {
			t.Errorf("%+v costs %d", testCase, cost)
		}
	}
}
