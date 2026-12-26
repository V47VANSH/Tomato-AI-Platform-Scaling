package shared

import (
	"strings"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
)

func TestAConversationKeepsItsModel(t *testing.T) {
	server := miniredis.RunT(t)
	redis := startGateway(t, server.Addr())
	if model, isKnown := redis.ModelOf(t.Context(), "call 0000000000"); isKnown || model != "" {
		t.Errorf("nobody has answered it yet, got %q", model)
	}
	redis.Remember(t.Context(), "call 0000000000", "a-model", time.Hour)
	if model, isKnown := redis.ModelOf(t.Context(), "call 0000000000"); !isKnown || model != "a-model" {
		t.Errorf("got %q, %t", model, isKnown)
	}
	for _, key := range server.Keys() {
		if strings.Contains(key, "0000000000") {
			t.Error("the name of a conversation can be a phone number, and it is readable")
		}
	}
	server.FastForward(time.Hour + time.Second)
	if _, isKnown := redis.ModelOf(t.Context(), "call 0000000000"); isKnown {
		t.Error("it should be forgotten after an hour")
	}

	// Without Redis the conversation goes on, perhaps with another model.
	server.Close()
	redis.Remember(t.Context(), "call 0000000000", "a-model", time.Hour)
	if _, isKnown := redis.ModelOf(t.Context(), "call 0000000000"); isKnown {
		t.Error("nobody can know it")
	}
}
