package routing

import (
	"fmt"
	"math"
	"slices"
	"strings"
	"testing"
	"time"
)

func names(candidates []Candidate) string {
	var list []string
	for _, candidate := range candidates {
		list = append(list, candidate.Model)
	}
	return strings.Join(list, " ")
}

func order(t *testing.T, strategyName string, candidates []Candidate, situation Situation) string {
	t.Helper()
	strategy, exists := Find(strategyName)
	if !exists {
		t.Fatalf("there is no strategy %q", strategyName)
	}
	before := names(candidates)
	ordered := strategy.Order(candidates, situation)
	if names(candidates) != before {
		t.Error("the route itself was changed, which other requests use at the same time")
	}
	return names(ordered)
}

func TestWhoCanServeARequest(t *testing.T) {
	candidates := []Candidate{
		{Model: "small", ContextWindow: 1000},
		{Model: "tools", ContextWindow: 1000, SupportsTools: true},
		{Model: "large", ContextWindow: 1001, SupportsJSONSchema: true},
	}
	cases := []struct {
		needs    Needs
		expected string
		leftOut  string
	}{
		{Needs{}, "small tools large", ""},
		{Needs{Tools: true}, "tools", "small:no_tools large:no_tools"},
		{Needs{InputTokens: 600, OutputTokens: 400}, "small tools large", ""},
		{Needs{InputTokens: 601, OutputTokens: 400}, "large", "small:too_long tools:too_long"},
		{Needs{InputTokens: 600, OutputTokens: 401}, "large", "small:too_long tools:too_long"},
		{Needs{InputTokens: 601, OutputTokens: 401}, "small tools large", ""}, // too long for all, by our estimate
		{Needs{Tools: true, InputTokens: 1001}, "tools", "small:no_tools large:no_tools"},
		{Needs{JSONSchema: true}, "large", "small:no_json_schema tools:no_json_schema"},
		{Needs{JSONSchema: true, InputTokens: 2000}, "large", "small:no_json_schema tools:no_json_schema"}, // not the length: it is too long for all
		{Needs{JSONSchema: true, Tools: true}, "tools", "small:no_tools large:no_tools"},                   // nobody can do both, and tools are a must
	}
	for _, testCase := range cases {
		var leftOut []string
		got := names(Capable(candidates, testCase.needs, func(model string, reason Reason) { leftOut = append(leftOut, model+":"+string(reason)) }))
		if got != testCase.expected || strings.Join(leftOut, " ") != testCase.leftOut {
			t.Errorf("%+v: %q without %q, expected %q without %q", testCase.needs, got, leftOut, testCase.expected, testCase.leftOut)
		}
	}
}

func TestNoModelHasTools(t *testing.T) {
	if got := Capable([]Candidate{{Model: "small", ContextWindow: 1000}}, Needs{Tools: true}, func(string, Reason) {}); len(got) != 0 {
		t.Errorf("got %v", got)
	}
}

func TestUnknownStrategy(t *testing.T) {
	if _, exists := Find("random"); exists {
		t.Error("a strategy that nobody wrote was found")
	}
}

func TestCheapest(t *testing.T) {
	candidates := []Candidate{
		{Model: "cheap-answer", InputPrice: 300, OutputPrice: 100, Position: 1},
		{Model: "cheap-question", InputPrice: 100, OutputPrice: 300, Position: 2},
	}
	cases := []struct {
		needs    Needs
		expected string
	}{
		{Needs{InputTokens: 100, OutputTokens: 10}, "cheap-question cheap-answer"},
		{Needs{InputTokens: 10, OutputTokens: 100}, "cheap-answer cheap-question"},
		{Needs{InputTokens: 50, OutputTokens: 50}, "cheap-answer cheap-question"}, // equal, so the team's order counts
	}
	for _, testCase := range cases {
		if got := order(t, "cheapest", candidates, Situation{Needs: testCase.needs}); got != testCase.expected {
			t.Errorf("%+v: %q, expected %q", testCase.needs, got, testCase.expected)
		}
	}
}

func TestFastest(t *testing.T) {
	speeds := map[string]time.Duration{"slow": 900 * time.Millisecond, "quick": 200 * time.Millisecond, "also-quick": 200 * time.Millisecond}
	situation := Situation{Session: "one that tries nothing", FirstWord: func(model string) (time.Duration, bool) {
		speed, isKnown := speeds[model]
		return speed, isKnown
	}}
	candidates := []Candidate{{Model: "slow", Position: 1}, {Model: "also-quick", Position: 3}, {Model: "quick", Position: 2}, {Model: "new", Position: 4}}
	if got := order(t, "fastest", candidates, situation); got != "quick also-quick slow new" {
		t.Errorf("the order is %q", got)
	}

	clear(speeds) // we know nothing at all, so the team's own order counts
	if got := order(t, "fastest", candidates, situation); got != "slow quick also-quick new" {
		t.Errorf("without any measurement the order is %q", got)
	}
}

// Enough requests to learn the speed of a new model soon, and so few that hardly anybody notices if it is slow.
func TestOneInTwentyTriesAnUnknownModel(t *testing.T) {
	candidates := []Candidate{{Model: "known"}, {Model: "new"}}
	const requests = 20_000
	tried := 0
	for number := range requests {
		situation := Situation{Session: fmt.Sprintf("request-%d", number), FirstWord: func(model string) (time.Duration, bool) {
			return time.Second, model == "known"
		}}
		if order(t, "fastest", candidates, situation) == "new known" {
			tried++
		}
	}
	if share := 100 * float64(tried) / requests; math.Abs(share-5) > 0.6 { // about four times the normal spread
		t.Errorf("%.1f%% of the requests tried the new model, expected 5%%", share)
	}
}

func TestBestQuality(t *testing.T) {
	score := func(value float64) *float64 { return &value }
	candidates := []Candidate{
		{Model: "unknown", Position: 1}, {Model: "worst", Quality: score(0), Position: 2},
		{Model: "good", Quality: score(0.7), Position: 3}, {Model: "best", Quality: score(1), Position: 4},
	}
	if got := order(t, "best_quality", candidates, Situation{}); got != "best good worst unknown" {
		t.Errorf("the order is %q", got)
	}
}

func TestWeightsBecomeShares(t *testing.T) {
	candidates := []Candidate{{Model: "a", Weight: 70}, {Model: "b", Weight: 20}, {Model: "c", Weight: 10}, {Model: "reserve", Weight: 0}}
	const sessions = 20_000
	first := map[string]int{}
	for number := range sessions {
		got := order(t, "weighted", candidates, Situation{Session: fmt.Sprintf("session-%d", number)})
		if !strings.HasSuffix(got, " reserve") {
			t.Fatalf("a model without weight is not last: %q", got)
		}
		first[got[:1]]++
	}
	for _, candidate := range candidates[:3] {
		share := 100 * float64(first[candidate.Model]) / sessions
		if math.Abs(share-float64(candidate.Weight)) > 1.5 { // about four times the normal spread
			t.Errorf("%s got %.1f%% of the sessions, expected %d%%", candidate.Model, share, candidate.Weight)
		}
	}
}

func TestASessionKeepsItsModel(t *testing.T) {
	candidates := []Candidate{{Model: "a", Weight: 1}, {Model: "b", Weight: 1}, {Model: "c", Weight: 1}}
	withoutC := candidates[:2]
	for number := range 200 {
		situation := Situation{Session: fmt.Sprintf("session-%d", number)}
		before := order(t, "weighted", candidates, situation)
		if again := order(t, "weighted", candidates, situation); again != before {
			t.Fatalf("the order changed from %q to %q", before, again)
		}
		// When a model leaves the route, only its own sessions move.
		if after := order(t, "weighted", withoutC, situation); !strings.HasPrefix(before, "c") && after[0] != before[0] {
			t.Errorf("a session moved from %q to %q", before, after)
		}
	}
}

func TestADrawIsNeverZero(t *testing.T) {
	var draws []float64
	for number := range 10_000 {
		draws = append(draws, draw(fmt.Sprint(number), "model"))
	}
	if slices.Min(draws) <= 0 || slices.Max(draws) > 1 {
		t.Errorf("the draws are between %v and %v", slices.Min(draws), slices.Max(draws))
	}
	if draw("ab", "c") == draw("a", "bc") {
		t.Error("two different pairs of names give the same number")
	}
}

func TestSpeeds(t *testing.T) {
	start := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	speeds := NewSpeeds()
	expect := func(now time.Time, expected time.Duration, isKnown bool) {
		t.Helper()
		if got, known := speeds.FirstWord("model", now); got != expected || known != isKnown {
			t.Errorf("got %s and %t, expected %s and %t", got, known, expected, isKnown)
		}
	}
	expect(start, 0, false)

	speeds.Add("model", start, 100*time.Millisecond)
	expect(start, 100*time.Millisecond, true)
	speeds.Add("model", start, 200*time.Millisecond)
	expect(start, 120*time.Millisecond, true) // a fifth of the way to the new one
	speeds.Add("model", start, 20*time.Millisecond)
	expect(start, 100*time.Millisecond, true)
	speeds.Add("other", start, time.Second)
	expect(start, 100*time.Millisecond, true)

	expect(start.Add(5*time.Minute), 100*time.Millisecond, true)
	expect(start.Add(5*time.Minute+1), 0, false)
	speeds.Add("model", start.Add(6*time.Minute), 300*time.Millisecond) // the old average no longer counts
	expect(start.Add(6*time.Minute), 300*time.Millisecond, true)
}

func TestOneBadMomentMakesNoModelSlow(t *testing.T) {
	now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	speeds := NewSpeeds()
	const limit = time.Second
	if speeds.IsSlow("model", now, limit) {
		t.Error("nobody has measured it")
	}
	for count, expected := range []bool{false, false, true, true} {
		speeds.Add("model", now, limit+time.Millisecond)
		if speeds.IsSlow("model", now, limit) != expected {
			t.Errorf("after %d slow answers it should be %t", count+1, expected)
		}
	}
	if speeds.IsSlow("model", now, limit+time.Millisecond) {
		t.Error("exactly the limit is not slow")
	}
	if speeds.IsSlow("model", now.Add(speedIsOldAfter+1), limit) {
		t.Error("it may try again after five minutes")
	}
}

func TestAWaitThatWasGivenUp(t *testing.T) {
	now := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	speeds := NewSpeeds()
	for _, step := range []struct{ waited, expected time.Duration }{
		{10 * time.Second, 10 * time.Second}, // all that we know
		{5 * time.Second, 10 * time.Second},  // it is known to take longer than that, so this is no news
		{20 * time.Second, 12 * time.Second},
	} {
		speeds.AddAtLeast("model", now, step.waited)
		if average, _ := speeds.FirstWord("model", now); average != step.expected {
			t.Errorf("after %s: got %s, expected %s", step.waited, average, step.expected)
		}
	}
}

func TestOneModelComesFirst(t *testing.T) {
	models := []Candidate{{Model: "a"}, {Model: "b"}, {Model: "c"}}
	for chosen, expected := range map[string]string{"b": "b a c", "a": "a b c", "gone": "a b c"} {
		if got := names(First(models, chosen)); got != expected {
			t.Errorf("%s: got %s, expected %s", chosen, got, expected)
		}
	}
}
