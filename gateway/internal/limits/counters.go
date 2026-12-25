package limits

import (
	"encoding/json/v2"
	"fmt"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/records"
)

// india is the time that budgets follow: a day ends at midnight in India. There is no summer time, so the difference to
// the world's time never changes.
var india = time.FixedZone("India", 5*60*60+30*60)

// counter is what somebody has used in one period. Redis has one entry for each.
type counter struct {
	key      string
	window   window
	limit    config.Budget        // without limits if the team has no budget for this period
	isShared bool                 // the allowance that all test teams have together
	drawnBy  *config.CountedLimit // nil: it is a budget of the team
	team     string               // whose budget it is
}

// window is the time in which a counter adds up.
type window struct {
	name     string
	resetsIn time.Duration // 0: never
}

// windowOf returns the period around now. All of them follow the calendar and the clock of India.
func windowOf(period config.Period, now time.Time) window {
	now = now.In(india)
	year, month, day := now.Date()
	var name string
	var end time.Time // Go turns the 32nd of a month into the 1st of the next, and the hour 24 into the next day
	switch period {
	case config.PerMinute:
		name, end = now.Format("2006-01-02T15:04"), time.Date(year, month, day, now.Hour(), now.Minute()+1, 0, 0, india)
	case config.PerHour:
		name, end = now.Format("2006-01-02T15"), time.Date(year, month, day, now.Hour()+1, 0, 0, 0, india)
	case config.PerDay:
		name, end = now.Format("2006-01-02"), time.Date(year, month, day+1, 0, 0, 0, 0, india)
	case config.PerWeek:
		sinceMonday := (int(now.Weekday()) + 6) % 7 // Go begins its week on Sunday
		monday := time.Date(year, month, day-sinceMonday, 0, 0, 0, 0, india)
		name, end = "week-"+monday.Format("2006-01-02"), monday.AddDate(0, 0, 7)
	case config.PerMonth:
		name, end = now.Format("2006-01"), time.Date(year, month+1, 1, 0, 0, 0, 0, india)
	case config.PerQuarter:
		quarter := (int(month) - 1) / 3
		name, end = fmt.Sprintf("%d-Q%d", year, quarter+1), time.Date(year, time.Month(quarter*3+4), 1, 0, 0, 0, 0, india)
	default:
		return window{name: "total"}
	}
	return window{name: name, resetsIn: end.Sub(now)}
}

// countersOf returns the counters that a request must fit into, and is added to.
//
// The three periods of a budget are counted for every team, also without a budget. A budget for a month that is set on the
// 15th must know what was spent since the 1st. A limit counts from the moment when it was made.
func countersOf(ask Ask, testAllowance int64, now time.Time) []counter {
	var counters []counter
	if team := ask.Key.Team; !ask.IsPart && !ask.IsTool {
		for _, period := range []config.Period{config.PerDay, config.PerMonth, config.PerTeam} {
			window := windowOf(period, now)
			counters = append(counters, counter{key: "tomato:bud:{" + team.ID + "}:" + window.name, window: window, limit: budgetFor(team, period), team: team.ID})
		}
		if team.IsTest {
			today := windowOf(config.PerDay, now)
			counters = append(counters, counter{
				key: "tomato:bud:test-teams:" + today.name, window: today, isShared: true,
				limit: config.Budget{Period: config.PerDay, MicroRupees: &testAllowance},
			})
		}
	}
	for _, limit := range ask.Limits {
		window := windowOf(limit.Budget.Period, now)
		counters = append(counters, counter{
			key: limitCounters + limit.ID + ":" + limit.Subject + ":" + window.name, window: window, limit: limit.Budget, drawnBy: &limit,
		})
	}
	return counters
}

// limitCounters is how the names of all counters of limits begin. The ledger keeps the rest of the name.
const limitCounters = "tomato:lim:"

func budgetFor(team *config.Team, period config.Period) config.Budget {
	for _, budget := range team.Budgets {
		if budget.Period == period {
			return budget
		}
	}
	return config.Budget{Period: period}
}

// refuses says whether somebody who has used up this counter is stopped. Otherwise somebody is only told.
func (counter counter) refuses() bool {
	return counter.drawnBy == nil || !counter.drawnBy.OnlyWarns
}

func (counter counter) refusal(reason Reason) *Refusal {
	refusal := &Refusal{Reason: reason, Period: counter.limit.Period, IsShared: counter.isShared, RetryAfter: counter.window.resetsIn, counter: counter.key}
	if counter.drawnBy != nil {
		refusal.Limit = counter.drawnBy.Limit
	}
	return refusal
}

// forgetAfter returns seconds, or 0 for a counter that is kept for ever. It is longer than the period itself, for requests
// that begin before its end and are paid for after it.
func (counter counter) forgetAfter() int {
	if counter.window.resetsIn == 0 {
		return 0
	}
	keptLonger := 24 * time.Hour
	if period := counter.limit.Period; period == config.PerMinute || period == config.PerHour {
		keptLonger = time.Hour // there are too many of them to keep them for a day
	}
	return int((counter.window.resetsIn + keptLonger).Seconds())
}

// about says for an alert whose counter it is, as JSON. Empty: nobody is told about this one.
func (counter counter) about() string {
	limit := counter.limit
	if counter.isShared || limit.MicroRupees == nil && limit.Tokens == nil && limit.Requests == nil {
		return ""
	}
	about := records.AlertAbout{Counter: counter.key, Period: string(limit.Period)}
	if counter.drawnBy == nil {
		about.TeamID = counter.team
	} else {
		about.LimitID, about.Subject = counter.drawnBy.ID, counter.drawnBy.Subject
	}
	text, err := json.Marshal(about)
	if err != nil {
		panic(err) // words can always be written
	}
	return string(text)
}
