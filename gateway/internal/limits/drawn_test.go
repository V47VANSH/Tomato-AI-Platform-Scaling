package limits

import (
	"slices"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

func limitOf(id, subject string, budget config.Budget) config.CountedLimit {
	return config.CountedLimit{Limit: &config.Limit{ID: id, Name: id, Budget: budget}, Subject: subject}
}

func TestEveryPeriodBeginsAndEndsInIndia(t *testing.T) {
	late := time.Date(2026, 12, 31, 23, 59, 30, 0, india) // a Thursday
	cases := map[config.Period]window{
		config.PerMinute:  {"2026-12-31T23:59", 30 * time.Second},
		config.PerHour:    {"2026-12-31T23", 30 * time.Second},
		config.PerDay:     {"2026-12-31", 30 * time.Second},
		config.PerWeek:    {"week-2026-12-28", 3*24*time.Hour + 30*time.Second},
		config.PerMonth:   {"2026-12", 30 * time.Second},
		config.PerQuarter: {"2026-Q4", 30 * time.Second},
		config.PerTeam:    {"total", 0},
	}
	for period, expected := range cases {
		if got := windowOf(period, late.UTC()); got != expected {
			t.Errorf("%s: %+v", period, got)
		}
	}
	sunday := time.Date(2027, 1, 3, 12, 0, 0, 0, india)
	if got := windowOf(config.PerWeek, sunday); got.name != "week-2026-12-28" || got.resetsIn != 12*time.Hour {
		t.Errorf("a Sunday is the last day of its week: %+v", got)
	}
}

func TestEachPersonHasALimitOfTheirOwn(t *testing.T) {
	desk := newDesk(t)
	key, budget := keyOf(teamWith()), config.Budget{Period: config.PerDay, MicroRupees: pointer(int64(2 * rupee))}
	first := []config.CountedLimit{limitOf("daily", "person:one", budget)}
	desk.limits = first
	desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: 2 * rupee})

	_, refusal := desk.admit(key, Amount{})
	if refusal == nil || refusal.Limit == nil || refusal.Limit.ID != "daily" || refusal.Reason != NoMoneyLeft || refusal.RetryAfter != 12*time.Hour {
		t.Fatalf("got %+v", refusal)
	}
	desk.limits = []config.CountedLimit{limitOf("daily", "person:two", budget)}
	desk.mustAdmit(key, Amount{})
	desk.limits = first
	desk.wait(12 * time.Hour)
	desk.mustAdmit(key, Amount{})
}

func TestRequestsAreCountedAsWell(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	desk.limits = []config.CountedLimit{limitOf("few", "together", config.Budget{Period: config.PerHour, Requests: pointer(int64(2))})}
	first := desk.mustAdmit(key, Amount{Requests: 1})
	second := desk.mustAdmit(key, Amount{Requests: 1})
	if _, refusal := desk.admit(key, Amount{Requests: 1}); refusal == nil || refusal.Reason != NoRequestsLeft {
		t.Fatalf("got %+v", refusal)
	}
	desk.settle(first, Amount{}) // no provider did anything
	third := desk.mustAdmit(key, Amount{Requests: 1})

	desk.settle(second, Amount{Requests: 1})
	desk.settle(third, Amount{Requests: 1})
	if _, refusal := desk.admit(key, Amount{Requests: 1}); refusal == nil || refusal.Reason != NoRequestsLeft {
		t.Errorf("two requests are done, and got %+v", refusal)
	}
}

func TestTheLimitOfAModelCountsNothingTwice(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	key.PerMinute = pointer(1)
	whole := desk.mustAdmit(key, Amount{})
	limits := []config.CountedLimit{limitOf("model", "model:a", config.Budget{Period: config.PerDay, MicroRupees: pointer(int64(rupee))})}
	part, refusal, err := desk.Admit(t.Context(), Ask{Request: whole.request + "/a", Key: key, Limits: limits, IsPart: true})
	if part == nil {
		t.Fatalf("got %+v, %v", refusal, err)
	}
	desk.settle(whole, Amount{MicroRupees: rupee})
	if err := desk.Settle(t.Context(), part, Amount{MicroRupees: rupee}, nil); err != nil {
		t.Fatal(err)
	}
	if counted := desk.counted("tomato:bud:{team}:total"); counted[0] != "1000000" {
		t.Errorf("the team has spent %s", counted[0])
	}
	if records, _ := desk.redis.Stream(UsageRecords); len(records) != 1 {
		t.Errorf("%d records", len(records))
	}
}

// Somebody is told at 75, 90, 95 and 100 percent, about each once.
func TestAlertsComeOnceForEachStep(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith(config.Budget{Period: config.PerMonth, MicroRupees: pointer(int64(100 * rupee))}))
	limit := limitOf("daily", "person:one", config.Budget{Period: config.PerDay, MicroRupees: pointer(int64(1000 * rupee))})
	limit.OnlyWarns = true
	desk.limits = []config.CountedLimit{limit}
	percents := func() (all []string) {
		entries, _ := desk.redis.Stream("tomato:alerts")
		for _, entry := range entries {
			if entry.Values[0] != "about" || entry.Values[2] != "what" || entry.Values[3] != "money" {
				t.Errorf("got %v", entry.Values)
			}
			all = append(all, entry.Values[5])
		}
		return all
	}
	for _, step := range []struct {
		rupees int64
		alerts int
	}{{74, 0}, {1, 1}, {1, 1}, {22, 2}, {1, 2}} {
		desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: step.rupees * rupee})
		if got := percents(); len(got) != step.alerts {
			t.Fatalf("after ₹%d more: %v", step.rupees, got)
		}
	}
	if got := percents(); got[0] != "75" || got[1] != "95" { // 90 was passed on the way, and one alert is enough
		t.Errorf("got %v", got)
	}
	entries, _ := desk.redis.Stream("tomato:alerts")
	if about := entries[0].Values[1]; about != `{"counter":"tomato:bud:{team}:2026-12","period":"month","team_id":"team"}` {
		t.Errorf("about %s", about)
	}

	// The team gets a bigger budget. Then the steps begin again, and the limit that only warns never stops anybody.
	key.Team.Budgets[0].MicroRupees = pointer(int64(5000 * rupee))
	desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: 2000 * rupee})
	desk.mustAdmit(key, Amount{})
	if got := percents(); len(got) != 3 || got[2] != "100" {
		t.Errorf("got %v", got)
	}
	desk.settle(desk.mustAdmit(key, Amount{}), Amount{MicroRupees: 1651 * rupee}) // now ₹3,750 of ₹5,000
	if got := percents(); len(got) != 4 || got[3] != "75" {
		t.Errorf("after the change of the budget: %v", got)
	}
}

func TestALimitHoldsWithoutRedis(t *testing.T) {
	desk := newKeptDesk(t, 2)
	key := keyOf(teamWith())
	desk.limits = []config.CountedLimit{limitOf("daily", "person:one", config.Budget{Period: config.PerDay, MicroRupees: pointer(int64(rupee))})}
	desk.mustSettle(desk.mustAsk(key, Amount{}), Amount{MicroRupees: rupee})
	if _, refusal, _ := desk.ask(key, Amount{}); refusal == nil {
		t.Fatal("not refused")
	}
	desk.redisIsDown(true)
	if _, refusal, _ := desk.ask(key, Amount{}); refusal == nil || refusal.Limit == nil {
		t.Errorf("Redis is away, and the limit is forgotten: %+v", refusal)
	}
	desk.limits = []config.CountedLimit{limitOf("quick", "together", config.Budget{Period: config.PerMinute, Requests: pointer(int64(6))})}
	for range 3 { // each of the two gateways takes a half
		desk.mustAsk(key, Amount{Requests: 1})
	}
	if admission, _, _ := desk.ask(key, Amount{Requests: 1}); admission != nil {
		t.Error("a gateway has taken more than its share")
	}
}

func TestTheLedgerFillsTheLimits(t *testing.T) {
	desk := newDesk(t)
	key := keyOf(teamWith())
	desk.limits = []config.CountedLimit{
		limitOf("daily", "person:one", config.Budget{Period: config.PerDay, MicroRupees: pointer(int64(rupee))}),
		limitOf("quick", "together", config.Budget{Period: config.PerMinute, Requests: pointer(int64(60))}),
	}
	counted := desk.mustAdmit(key, Amount{}).CountedIn()
	if len(counted) != 1 || counted[0].LimitID != "daily" || counted[0].Subject != "person:one" || !counted[0].EndsAt.Equal(noon.Add(12*time.Hour)) {
		t.Fatalf("got %+v", counted)
	}
	desk.redis.FlushAll()
	ledger := ledgerOf(t)
	ledger.counted = []Counted{{Counter: counted[0].Counter, EndsAt: counted[0].EndsAt, Used: Amount{MicroRupees: rupee}}}
	if err := Refill(t.Context(), desk.client, ledger, noon); err != nil {
		t.Fatal(err)
	}
	if _, refusal := desk.admit(key, Amount{}); refusal == nil || refusal.Limit.ID != "daily" {
		t.Errorf("what was spent before is forgotten: %+v", refusal)
	}
}

func TestAlertsTellWhatIsRunningOut(t *testing.T) {
	desk := newDesk(t)
	desk.limits = []config.CountedLimit{
		limitOf("words", "together", config.Budget{Period: config.PerDay, Tokens: pointer(int64(100))}),
		limitOf("few", "together", config.Budget{Period: config.PerDay, Requests: pointer(int64(1))}),
	}
	desk.settle(desk.mustAdmit(keyOf(teamWith()), Amount{Requests: 1}), Amount{Tokens: 80, Requests: 1})
	entries, _ := desk.redis.Stream("tomato:alerts")
	var told []string
	for _, entry := range entries {
		told = append(told, entry.Values[3]+" "+entry.Values[5])
	}
	if !slices.Equal(told, []string{"tokens 75", "requests 100"}) {
		t.Errorf("got %q", told)
	}
}

func TestHowLongACounterIsKept(t *testing.T) {
	for period, expected := range map[config.Period]time.Duration{
		config.PerMinute: time.Hour + time.Minute, config.PerHour: 2 * time.Hour, config.PerDay: 36 * time.Hour, config.PerTeam: 0,
	} {
		key := keyOf(teamWith())
		all := countersOf(Ask{Key: key, IsPart: true, Limits: []config.CountedLimit{limitOf("one", "together", config.Budget{Period: period})}}, 0, noon)
		if got := all[0].forgetAfter(); got != int(expected.Seconds()) {
			t.Errorf("%s: %d seconds and not %s", period, got, expected)
		}
	}
}

func TestWhichCountersSomebodyIsToldAbout(t *testing.T) {
	some := pointer(int64(1))
	for name, testCase := range map[string]struct {
		counter counter
		isTold  bool
	}{
		"money":                  {counter{limit: config.Budget{MicroRupees: some}}, true},
		"tokens":                 {counter{limit: config.Budget{Tokens: some}}, true},
		"requests":               {counter{limit: config.Budget{Requests: some}}, true},
		"no limit":               {counter{}, false},
		"all test teams at once": {counter{limit: config.Budget{MicroRupees: some}, isShared: true}, false},
	} {
		if got := testCase.counter.about(); (got != "") != testCase.isTold {
			t.Errorf("%s: got %q", name, got)
		}
	}
}

// A limit that never begins again has no end, neither in the ledger nor in Redis.
func TestALimitForEverIsFilledForEver(t *testing.T) {
	desk := newDesk(t)
	desk.limits = []config.CountedLimit{limitOf("ever", "together", config.Budget{Period: config.PerTeam, Requests: pointer(int64(1))})}
	counted := desk.mustAdmit(keyOf(teamWith()), Amount{Requests: 1}).CountedIn()
	if len(counted) != 1 || counted[0].EndsAt != nil {
		t.Fatalf("got %+v", counted)
	}
	desk.redis.FlushAll()
	ledger := ledgerOf(t)
	ledger.counted = []Counted{{Counter: counted[0].Counter, Used: Amount{Requests: 1}}}
	if err := Refill(t.Context(), desk.client, ledger, noon); err != nil {
		t.Fatal(err)
	}
	if desk.redis.TTL(limitCounters+counted[0].Counter) != 0 {
		t.Error("Redis would forget it")
	}
	if _, refusal := desk.admit(keyOf(teamWith()), Amount{Requests: 1}); refusal == nil {
		t.Error("what was used before is forgotten")
	}
}

func TestWhatIsTakenAwayFromAnAmount(t *testing.T) {
	amount := Amount{MicroRupees: 1, Tokens: 2, Requests: 3}
	if amount.plus(amount.negative()) != (Amount{}) {
		t.Errorf("got %+v", amount.negative())
	}
}
