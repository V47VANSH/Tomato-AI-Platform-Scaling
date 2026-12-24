package limits

import (
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

// india is the time that budgets follow: a day ends at midnight in India. There is no summer time, so the difference to
// the world's time never changes.
var india = time.FixedZone("India", 5*60*60+30*60)

// counter is what a team has used in one period. Redis has one entry for each.
type counter struct {
	key      string
	resetsIn time.Duration // 0: never
	limit    config.Budget // without limits if the team has no budget for this period
	isShared bool          // the allowance that all test teams have together
}

// countersOf returns the counters that a request must fit into, and is added to.
//
// All three periods are counted for every team, also without a budget. A budget for a month that is set on the 15th must
// know what was spent since the 1st.
func countersOf(team *config.Team, testAllowance int64, now time.Time) []counter {
	now = now.In(india)
	year, month, day := now.Date()
	tomorrow := time.Date(year, month, day+1, 0, 0, 0, 0, india) // Go turns the 32nd of a month into the 1st of the next
	nextMonth := time.Date(year, month+1, 1, 0, 0, 0, 0, india)

	prefix := "tomato:bud:{" + team.ID + "}:"
	counters := []counter{
		{key: prefix + now.Format("2006-01-02"), resetsIn: tomorrow.Sub(now), limit: budgetFor(team, config.PerDay)},
		{key: prefix + now.Format("2006-01"), resetsIn: nextMonth.Sub(now), limit: budgetFor(team, config.PerMonth)},
		{key: prefix + "total", limit: budgetFor(team, config.PerTeam)},
	}
	if team.IsTest {
		counters = append(counters, counter{
			key: "tomato:bud:test-teams:" + now.Format("2006-01-02"), resetsIn: tomorrow.Sub(now),
			limit: config.Budget{Period: config.PerDay, MicroRupees: &testAllowance}, isShared: true,
		})
	}
	return counters
}

func budgetFor(team *config.Team, period config.Period) config.Budget {
	for _, budget := range team.Budgets {
		if budget.Period == period {
			return budget
		}
	}
	return config.Budget{Period: period}
}
