package api

import (
	"encoding/json/v2"
	"net/http"
	"testing"

	"tomato-ai-platform/gateway/internal/pipeline"
	"tomato-ai-platform/gateway/internal/routing"
)

func TestAnExplanation(t *testing.T) {
	world := newWorld(t)
	response := world.send("POST", "/v1/explain", question)
	var got explanation
	if err := json.Unmarshal(response.Body.Bytes(), &got); err != nil || response.Code != http.StatusOK {
		t.Fatalf("%d %s", response.Code, response.Body)
	}
	if got.WouldAnswer == nil || *got.WouldAnswer != "model-one" || got.Route != "default" || got.DataLevel != "internal" || got.Refusal != nil {
		t.Errorf("got %s", response.Body)
	}
	if len(got.Models) != 2 || got.Models[1].ID != "model-two" || !got.Models[1].IsAsked || got.Models[1].Why == "" {
		t.Errorf("got the models %+v", got.Models)
	}
	if len(world.traces.all) != 0 {
		t.Error("there is a trace of a question that nobody asked")
	}

	response = world.send("POST", "/v1/explain", question, "X-Tomato-Data-Level", "restricted")
	got = explanation{}
	if err := json.Unmarshal(response.Body.Bytes(), &got); err != nil || got.Refusal == nil || got.Refusal.Status != http.StatusForbidden || got.WouldAnswer != nil {
		t.Errorf("restricted: %d %s", response.Code, response.Body)
	}
	expectError(t, world.send("POST", "/v1/explain", question, "Authorization", "Bearer wrong"), http.StatusUnauthorized, "invalid_api_key", "")
}

func TestEveryReasonHasWords(t *testing.T) {
	for _, reason := range []routing.Reason{
		pipeline.Named, pipeline.Conversation, pipeline.SlowLately, pipeline.ByStrategy, pipeline.TooSensitive, pipeline.ConditionNotMet,
		pipeline.OnlyFirst, pipeline.OtherKind, routing.NoTools, routing.TooLong, routing.NoJSONSchema,
	} {
		if reasons[reason] == "" {
			t.Errorf("%q has no words", reason)
		}
	}
}
