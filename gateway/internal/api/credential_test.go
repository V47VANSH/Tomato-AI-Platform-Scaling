package api

import (
	"maps"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestWhereTheKeyStands(t *testing.T) {
	for _, test := range []struct {
		apiKey, authorization string
		speaksAnthropic       bool
		expected              string
	}{
		{"", "Bearer a", false, "Bearer a"},
		{"", "Bearer a", true, "Bearer a"},
		{"b", "", true, "Bearer b"},
		{"b", "Bearer a", true, "Bearer a"},
		{"b", "", false, ""}, // OpenAI's format has no such header
		{"", "", true, ""},
	} {
		request := httptest.NewRequest("POST", "/", nil)
		request.Header.Set("X-Api-Key", test.apiKey)
		request.Header.Set("Authorization", test.authorization)
		exchange := exchange{request: request, speaksAnthropic: test.speaksAnthropic}
		if got := exchange.credential(); got != test.expected {
			t.Errorf("%+v: got %q", test, got)
		}
	}
}

func TestWhichHeadersGoOnToAnthropic(t *testing.T) {
	got := headersOfFormat(http.Header{
		"Anthropic-Version": {"2023-06-01"}, "Anthropic-Beta": {"one", "two"}, "Anthropic-Workspace-Id": {"of somebody"},
		"Authorization": {"Bearer a"}, "X-Tomato-Labels": {"a=b"},
	})
	if !maps.Equal(got, map[string]string{"Anthropic-Version": "2023-06-01", "Anthropic-Beta": "one,two"}) {
		t.Errorf("got %v", got)
	}
}
