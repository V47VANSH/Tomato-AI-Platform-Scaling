package api

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/auth"
	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/pipeline"
)

func TestNobodyLeavesTheApprovedFolder(t *testing.T) {
	for path, expected := range map[string]string{
		"": "", "a/b": "a/b", "a/": "a/", "café one?x": "caf%C3%A9%20one%3Fx", "...": "...", "a..b": "a..b", "a%2Fb": "a%252Fb",
	} {
		if clean, isGood := cleanPath(path); !isGood || clean != expected {
			t.Errorf("%q: got %q, %t", path, clean, isGood)
		}
	}
	for _, path := range []string{".", "..", "a/../b", "a/.", `a\b`, "a\x00"} {
		if clean, isGood := cleanPath(path); isGood || clean != "" {
			t.Errorf("%q is let through as %q", path, clean)
		}
	}
}

func TestTheReplyOfAService(t *testing.T) {
	for name, test := range map[string]struct {
		reply             chat.Reply
		length, typeOfAll string
	}{
		"a text":            {chat.Reply{Status: http.StatusTeapot, ContentType: "text/plain", Body: []byte("Hello")}, "5", "text/plain"},
		"without a type":    {chat.Reply{Status: http.StatusOK, Body: []byte("a")}, "1", "application/octet-stream"},
		"there is nothing":  {chat.Reply{Status: http.StatusNoContent}, "", "application/octet-stream"},
		"a page is no page": {chat.Reply{Status: http.StatusOK, ContentType: "text/html", Body: []byte("<b>")}, "3", "text/html"},
	} {
		recorder := httptest.NewRecorder()
		(&exchange{response: recorder}).sendReply(pipeline.Answer{Whole: &chat.Completion{Reply: &test.reply}})
		header := recorder.Header()
		if recorder.Code != test.reply.Status || recorder.Body.String() != string(test.reply.Body) || header.Get("X-Content-Type-Options") != "nosniff" {
			t.Errorf("%s: %d %q %v", name, recorder.Code, recorder.Body, header)
		}
		if header.Get("Content-Length") != test.length || header.Get("Content-Type") != test.typeOfAll {
			t.Errorf("%s: %v", name, header)
		}
	}
}

func TestACallerCanGoAroundTheCache(t *testing.T) {
	for said, expected := range map[string]bool{"bypass": true, "": false, "hit": false} {
		request := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(question))
		request.Header.Set(cacheHeader, said)
		got, problem := readQuestion(&exchange{request: request, response: httptest.NewRecorder()}, auth.Caller{Key: &config.Key{}}, openAI.read)
		if problem != nil || got.SkipsCache != expected {
			t.Errorf("%q: %t, %v", said, got.SkipsCache, problem)
		}
	}
}

func TestATimeThatNobodyKnowsIsNotZero(t *testing.T) {
	if ifKnown(0) != nil {
		t.Error("an unknown time is told as a very good one")
	}
	if got := ifKnown(1500 * time.Millisecond); got == nil || *got != 1500 {
		t.Errorf("got %v", got)
	}
}
