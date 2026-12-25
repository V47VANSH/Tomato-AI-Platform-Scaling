package records

// AlertStream is the line in Redis from which the control plane takes alerts: somebody has used 75, 90, 95 or 100 percent of
// what they may use. settle.lua writes them (docs/decisions/0052).
const AlertStream = "tomato:alerts"

// AlertAbout says whose budget or limit an alert is about. One of the two ids is set.
type AlertAbout struct {
	Counter string `json:"counter"` // the same one is never told twice about
	Period  string `json:"period"`
	TeamID  string `json:"team_id,omitzero"` // of a budget
	LimitID string `json:"limit_id,omitzero"`
	Subject string `json:"subject,omitzero"` // of a limit, such as "person:4f0c…"
}
