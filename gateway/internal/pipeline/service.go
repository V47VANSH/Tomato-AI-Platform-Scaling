package pipeline

import (
	"fmt"
	"net/http"
	"strings"
	"unicode/utf8"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/guardrails"
)

// This file is what is different for a web service that is no model (docs/decisions/0049).

// inspectCall looks for personal data. A service gets the call as it is, so what we find does not go away: it makes the call
// more sensitive, and then only a service that may get such data is asked.
func inspectCall(request chat.Request, team *config.Team) (inspected, Findings, *chat.Error) {
	written, original := request, request.Call
	clean, hidden, isReadable := guardrails.HideInCall(*original)
	request.Call = &clean
	result, findings := inspected{original: written, request: request, hidden: hidden, call: original}, Findings{PersonalData: hidden.Counts()}
	if !hidden.IsEmpty() || !isReadable {
		result.level = config.Confidential
	}
	if team.PersonalData == config.RefusePersonalData && !hidden.IsEmpty() {
		return result, findings, refusePersonalData(hidden)
	}
	return result, findings, nil
}

// chooseService finds the one service that was named. Nothing stands behind it, and it is asked only once: a call can have an
// effect, and nobody knows whether one that failed had it already.
func chooseService(question Question, permit config.Permit, story *story) ([]choice, *chat.Error) {
	name, model := question.Request.Model, permit.Model
	story.route, story.strategy = "", direct
	if model == nil || model.Kind != config.Service {
		return nil, chat.InvalidRequest("", fmt.Sprintf("There is no web service %q. GET /v1/services lists those that you may use.", name))
	}
	approved, _ := chat.ReadApprovedCall(model.UpstreamName) // it was checked when the settings came
	if !approved.Allows(*question.Request.Call) {
		return nil, chat.InvalidRequest("", fmt.Sprintf("%q is only approved for %s %s.", name, approved.Method, approved.Path))
	}
	if !model.MayGet(question.DataLevel) {
		problem := tooSensitive(fmt.Sprintf("The web service %q", name), question.DataLevel)
		problem.Message += " Personal data makes it confidential, and so does content that is no text."
		return nil, problem
	}
	return []choice{{model: model, rules: config.Rules{Tries: 1}}}, nil
}

// noteReply writes down a reply for the trace, and says whether it costs something: one that refuses the call does not.
func (meter *meter) noteReply(reply *chat.Reply) (costs bool) {
	meter.told = &chat.Usage{} // a call has a price of its own, and no tokens
	text := fmt.Sprintf("(%d bytes of %s)", len(reply.Body), reply.ContentType)
	if utf8.Valid(reply.Body) {
		text = string(reply.Body)
	}
	meter.said.add(chat.Delta{Content: &text})
	return reply.Status < http.StatusBadRequest
}

// describeCall expects a call without personal data.
func describeCall(name string, call chat.Call) chat.Message {
	text := call.Method + " " + name
	if call.Rest != "" {
		text += "/" + strings.TrimPrefix(call.Rest, "/")
	}
	if call.Query != "" {
		text += "?" + call.Query
	}
	if len(call.Body) > 0 {
		text += "\n" + string(call.Body)
	}
	return say("user", text)
}
