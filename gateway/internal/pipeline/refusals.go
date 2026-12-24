package pipeline

import (
	"fmt"
	"strconv"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/limits"
)

// comeBackSoon is for a fault of ours that is probably over in a moment.
const comeBackSoon = time.Second

const microRupeesPerRupee = 1_000_000

// explainRefusal says which limit was reached and when it is worth coming back.
func explainRefusal(refusal *limits.Refusal, key *config.Key) *chat.Error {
	switch {
	case refusal.Reason == limits.TooManyRequests:
		who := "This API key"
		if key.ID == nil {
			who = "You" // came with a pass from the console
		}
		return chat.TooManyRequests(fmt.Sprintf("%s may send %d requests a minute.", who, *key.PerMinute), refusal.RetryAfter)
	case refusal.IsShared:
		return chat.BudgetExceeded("All test teams together have used up what they may spend today. The budget of your own team is not the reason.", refusal.RetryAfter)
	}
	return chat.BudgetExceeded(fmt.Sprintf("Your team has used up its budget of %s%s", budgetOf(key.Team, refusal), whenItBeginsAnew(refusal.Period)), refusal.RetryAfter)
}

// budgetOf returns "₹500", "₹0.25" or "10000 tokens".
func budgetOf(team *config.Team, refusal *limits.Refusal) string {
	for _, budget := range team.Budgets {
		if budget.Period != refusal.Period {
			continue
		}
		if refusal.Reason == limits.NoTokensLeft {
			return fmt.Sprintf("%d tokens", *budget.Tokens)
		}
		return "₹" + strconv.FormatFloat(float64(*budget.MicroRupees)/microRupeesPerRupee, 'f', -1, 64)
	}
	return "nothing" // cannot happen: the refusal is about one of these budgets
}

func whenItBeginsAnew(period config.Period) string {
	switch period {
	case config.PerDay:
		return " for today. The next one begins at midnight in India."
	case config.PerMonth:
		return " for this month. The next one begins on the 1st."
	default:
		return ". It does not begin anew."
	}
}
