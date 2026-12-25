package api

import (
	"encoding/json/v2"
	"fmt"
	"net/http"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
)

const (
	mostChecksToTry = 20
	mostTextsToTry  = 5000
)

// trial is the body of POST /v1/guardrails/try. The checks come with it, so somebody can try them before they save them.
type trial struct {
	Checks []config.CheckDocument `json:"checks"`
	Texts  []textToTry            `json:"texts"`
}

type textToTry struct {
	Role string `json:"role"` // "user", "system" and so on, "tool" for what a tool gave back, "answer", or "call" for a tool call
	Text string `json:"text"`
}

type trialResult struct {
	Object   string                 `json:"object"`
	Found    []foundInTrial         `json:"found"`
	NotTried []guardrails.CheckKind `json:"not_tried"` // they ask a model or a web service, or look at labels
}

type foundInTrial struct {
	Text   int                  `json:"text"` // its place in the list, from 0
	Place  guardrails.Place     `json:"place"`
	Kind   guardrails.CheckKind `json:"kind"`
	Action config.Action        `json:"action"`
	Count  int                  `json:"count"`
}

// tryChecks serves POST /v1/guardrails/try. It says what checks would have found in texts, asks nobody and writes nothing
// down.
func (server *Server) tryChecks(exchange *exchange) {
	_, leave, problem := server.enter(exchange)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer leave()
	body, problem := readBody(exchange, largestBody)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	var asked trial
	if err := json.Unmarshal(body, &asked); err != nil {
		exchange.refuse(chat.InvalidRequest("", "The body is not valid JSON, or a field has the wrong type."))
		return
	}
	if len(asked.Checks) > mostChecksToTry || len(asked.Texts) > mostTextsToTry {
		exchange.refuse(chat.InvalidRequest("", fmt.Sprintf("At most %d checks and %d texts at once.", mostChecksToTry, mostTextsToTry)))
		return
	}

	result := trialResult{Object: "guardrail.trial", Found: []foundInTrial{}, NotTried: []guardrails.CheckKind{}}
	for number, document := range asked.Checks {
		check, err := config.ReadCheck(document)
		if err != nil || check.IsBroken {
			exchange.refuse(chat.InvalidRequest("checks", fmt.Sprintf("Check %d cannot be used. Look at its kind and its patterns.", number+1)))
			return
		}
		if check.AsksOutside() || check.Kind == guardrails.Labels {
			result.NotTried = append(result.NotTried, check.Kind)
			continue
		}
		for position, text := range asked.Texts {
			place := placeOf(text.Role)
			if place == guardrails.InQuestion && text.Role != "user" && !check.ReadsEverything() {
				continue // an instruction may say what users may not
			}
			if count := check.CountInTrace(text.Text); count > 0 {
				result.Found = append(result.Found, foundInTrial{Text: position, Place: place, Kind: check.Kind, Action: check.WhenFound, Count: count})
			}
		}
	}
	exchange.sendJSON(http.StatusOK, result)
}

func placeOf(role string) guardrails.Place {
	switch role {
	case "tool", "function":
		return guardrails.AfterTool
	case "answer":
		return guardrails.InAnswer
	case "call":
		return guardrails.BeforeTool
	}
	return guardrails.InQuestion
}
