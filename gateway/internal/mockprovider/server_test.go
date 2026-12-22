package mockprovider

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// noDelays keeps tests fast. Tests about time set their own delays.
var noDelays = Settings{}

// send gives one request to the mock provider and returns what it answered. Nothing goes over the network: the
// recorder stands in for the caller and keeps the answer.
func send(provider http.Handler, method, address, body string) *httptest.ResponseRecorder {
	recorder := httptest.NewRecorder()
	provider.ServeHTTP(recorder, httptest.NewRequest(method, address, strings.NewReader(body)))
	return recorder
}

func TestHealthSaysOK(t *testing.T) {
	answer := send(NewServer(noDelays), "GET", "/health", "")

	if answer.Code != http.StatusOK {
		t.Errorf("status is %d, expected 200", answer.Code)
	}
	if body := strings.TrimSpace(answer.Body.String()); body != `{"status":"ok"}` {
		t.Errorf("body is %s", body)
	}
}

func TestUnknownAddressIsNotFound(t *testing.T) {
	answer := send(NewServer(noDelays), "GET", "/something-else", "")

	if answer.Code != http.StatusNotFound {
		t.Errorf("status is %d, expected 404", answer.Code)
	}
}
