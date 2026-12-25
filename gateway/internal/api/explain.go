package api

import (
	"net/http"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/routing"
)

// explanation is the answer of POST /v1/explain.
type explanation struct {
	Object      string           `json:"object"`
	DataLevel   string           `json:"data_level"`
	Route       string           `json:"route"`
	Strategy    string           `json:"strategy"`
	WouldAnswer *string          `json:"would_answer"` // null: nobody, at this moment
	Models      []explainedModel `json:"models"`
	NotShown    int              `json:"not_shown"` // models of a route that belongs to another team
	Refusal     *refusal         `json:"refusal"`   // null: the request would not be refused
}

type explainedModel struct {
	ID          string         `json:"id"`
	Provider    string         `json:"provider"`
	IsAsked     bool           `json:"is_asked"`
	Reason      routing.Reason `json:"reason"` // for programs
	Why         string         `json:"why"`    // for people
	Breaker     string         `json:"breaker"`
	RestsForMs  int64          `json:"rests_for_ms"`
	FirstWordMs *int64         `json:"first_word_ms"` // null: nobody asked it lately
}

type refusal struct {
	Status  int    `json:"status"`
	Code    string `json:"code"`
	Message string `json:"message"`
}

var reasons = map[routing.Reason]string{
	pipeline.Named:        "The request names it.",
	pipeline.Conversation: "It answered this conversation before.",
	pipeline.SlowLately:   "It was slow lately, so it comes after the others.",
	pipeline.ByStrategy:   "The strategy of the route gives it this place.",

	pipeline.TooSensitive:    "It may not get data that is this sensitive.",
	pipeline.ConditionNotMet: "The route has it only for other requests: other applications, environments or labels.",
	pipeline.OnlyFirst:       "The route wants it only as the first choice, and never in place of another one.",
	pipeline.OtherKind:       "It is for another kind of request.",
	routing.NoTools:          "It cannot use tools, and the request has some.",
	routing.TooLong:          "The question and the longest answer do not fit into it.",
	routing.NoJSONSchema:     "It cannot keep to a JSON schema, and others can.",
}

// explain serves POST /v1/explain. It takes the body and the headers of a chat, and says which models it would go to. That
// it would be refused is an answer too, and no error.
func (server *Server) explain(exchange *exchange) {
	caller, leave, problem := server.enter(exchange)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	defer leave()
	question, problem := readQuestion(exchange, caller, openAI.read)
	if problem != nil {
		exchange.refuse(problem)
		return
	}
	found := server.pipeline.Explain(exchange.request.Context(), question)
	exchange.sendJSON(http.StatusOK, describe(found, string(question.DataLevel)))
}

func describe(found pipeline.Explanation, level string) explanation {
	answer := explanation{
		Object: "explanation", DataLevel: level, Route: found.Route, Strategy: found.Strategy,
		Models: []explainedModel{}, NotShown: found.NotShown, Refusal: describeRefusal(found.Refusal),
	}
	if model := found.WouldAnswer(); model != nil {
		answer.WouldAnswer = &model.Name
	}
	for _, outlook := range found.Outlooks {
		answer.Models = append(answer.Models, explainedModel{
			ID: outlook.Model.Name, Provider: outlook.Model.Facts.Provider, IsAsked: outlook.IsAsked,
			Reason: outlook.Reason, Why: reasons[outlook.Reason],
			Breaker: outlook.Breaker, RestsForMs: outlook.RestsFor.Milliseconds(), FirstWordMs: ifKnown(outlook.FirstWord),
		})
	}
	return answer
}

func describeRefusal(problem *chat.Error) *refusal {
	if problem == nil {
		return nil
	}
	return &refusal{Status: problem.Status, Code: problem.Code, Message: problem.Message}
}

func ifKnown(duration time.Duration) *int64 {
	if duration == 0 {
		return nil
	}
	number := duration.Milliseconds()
	return &number
}
