package config

import (
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func startControlPlane(t *testing.T, answer http.HandlerFunc) *ControlPlane {
	t.Helper()
	server := httptest.NewServer(answer)
	t.Cleanup(server.Close)
	return NewControlPlane(server.URL, "our-token", server.Client())
}

func TestFetchingSettings(t *testing.T) {
	example, err := os.ReadFile("../../../contracts/settings.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	controlPlane := startControlPlane(t, func(response http.ResponseWriter, request *http.Request) {
		if request.Method != http.MethodGet || request.URL.Path != "/internal/settings" || request.Header.Get("Authorization") != "Bearer our-token" {
			t.Errorf("we sent %s %s with %v", request.Method, request.URL, request.Header)
		}
		if request.Header.Get("If-None-Match") == `"`+version+`"` {
			response.WriteHeader(http.StatusNotModified)
			return
		}
		_, _ = response.Write(example)
	})

	document, err := controlPlane.FetchSettings(t.Context(), "")
	if err != nil || document == nil || document.Version != version || len(document.Keys) != 2 {
		t.Errorf("got %+v and %v", document, err)
	}
	if document, err := controlPlane.FetchSettings(t.Context(), version); document != nil || err != nil {
		t.Errorf("nothing is newer, but we got %+v and %v", document, err)
	}
}

func TestAtTheStartWeClaimNoVersion(t *testing.T) {
	controlPlane := startControlPlane(t, func(response http.ResponseWriter, request *http.Request) {
		if _, sent := request.Header["If-None-Match"]; sent {
			t.Error("we claim to have a version")
		}
		_, _ = response.Write([]byte(`{"v": 1, "version": "a"}`))
	})
	if _, err := controlPlane.FetchSettings(t.Context(), ""); err != nil {
		t.Error(err)
	}
}

func TestAnswersThatAreNoSettings(t *testing.T) {
	cases := []struct {
		name   string
		status int
		body   string
		reason string
	}{
		{"wrong token", http.StatusUnauthorized, "", "status 401"},
		{"a fault", http.StatusInternalServerError, `{"v": 1, "version": "a"}`, "status 500"},
		{"no JSON", http.StatusOK, "<html>", "not readable"},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			controlPlane := startControlPlane(t, func(response http.ResponseWriter, _ *http.Request) {
				response.WriteHeader(testCase.status)
				_, _ = response.Write([]byte(testCase.body))
			})
			document, err := controlPlane.FetchSettings(t.Context(), "")
			if document != nil || err == nil || !strings.Contains(err.Error(), testCase.reason) {
				t.Errorf("got %v and %v", document, err)
			}
		})
	}
}

func TestAControlPlaneThatCannotBeReached(t *testing.T) {
	for _, address := range []string{"http://127.0.0.1:1", "not an address\n"} {
		if _, err := NewControlPlane(address, "", http.DefaultClient).FetchSettings(t.Context(), ""); err == nil {
			t.Errorf("%q: there is no error", address)
		}
	}
}

func TestAnAnswerThatBreaksOff(t *testing.T) {
	controlPlane := startControlPlane(t, func(response http.ResponseWriter, _ *http.Request) {
		response.Header().Set("Content-Length", "1000")
		_, _ = response.Write([]byte(`{"v": 1, "version": "a"}`))
	})
	if _, err := controlPlane.FetchSettings(t.Context(), ""); err == nil {
		t.Error("half an answer was accepted")
	}
}

func TestAskingAboutACall(t *testing.T) {
	status, answer := http.StatusOK, `{"id": "1", "status": "refused", "reason": "Too much"}`
	controlPlane := startControlPlane(t, func(response http.ResponseWriter, request *http.Request) {
		question, _ := io.ReadAll(request.Body)
		if request.Method != http.MethodPost || request.URL.Path != "/internal/tool-calls" || request.Header.Get("Authorization") != "Bearer our-token" ||
			!strings.Contains(string(question), `"tool":"shop/refund"`) {
			t.Errorf("we sent %s %s with %s", request.Method, request.URL, question)
		}
		response.WriteHeader(status)
		_, _ = response.Write([]byte(answer))
	})
	call := WaitingCall{Tool: "shop/refund"}
	if decision, err := controlPlane.AskAboutCall(t.Context(), call); err != nil || decision.Status != "refused" || decision.Reason != "Too much" {
		t.Errorf("got %+v and %v", decision, err)
	}
	// Whatever is no clear answer must be an error, because only a clear answer lets a call through.
	for _, unclear := range []struct {
		status int
		answer string
	}{{http.StatusInternalServerError, `{"status": "approved"}`}, {http.StatusOK, `{"status": "appr`}} {
		status, answer = unclear.status, unclear.answer
		if decision, err := controlPlane.AskAboutCall(t.Context(), call); err == nil {
			t.Errorf("%d %s: got %+v", status, answer, decision)
		}
	}
	nobody := NewControlPlane("http://127.0.0.1:1", "our-token", http.DefaultClient)
	if _, err := nobody.AskAboutCall(t.Context(), call); err == nil {
		t.Error("nobody has answered")
	}
}
