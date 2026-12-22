package mockprovider

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

const chatAddress = "/v1/chat/completions"

// readAs turns a JSON answer into a Go value. [Shape any] means that the caller chooses the type: readAs[errorAnswer](...).
func readAs[Shape any](t *testing.T, answer *httptest.ResponseRecorder) Shape {
	t.Helper() // a failure is then reported at the line that called this function
	var value Shape
	if err := json.Unmarshal(answer.Body.Bytes(), &value); err != nil {
		t.Fatalf("the answer is not the expected JSON: %v\n%s", err, answer.Body)
	}
	return value
}

func TestRequestsWithMistakesAreRefused(t *testing.T) {
	cases := []struct {
		name   string
		body   string
		status int
		code   string
	}{
		{"not JSON", `hello`, http.StatusBadRequest, "invalid_request"},
		{"no messages", `{"model": "mock-ok"}`, http.StatusBadRequest, "invalid_request"},
		{"unknown model", `{"model": "mock-okay", "messages": [{"role": "user", "content": "Hi"}]}`,
			http.StatusNotFound, "model_not_found"},
		{"too large", strings.Repeat("x", largestBody+1), http.StatusRequestEntityTooLarge, "request_too_large"},
	}

	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			answer := send(NewServer(noDelays), "POST", chatAddress, testCase.body)

			if answer.Code != testCase.status {
				t.Errorf("status is %d, expected %d", answer.Code, testCase.status)
			}
			if details := readAs[errorAnswer](t, answer).Error; details.Code != testCase.code {
				t.Errorf("code is %q, expected %q", details.Code, testCase.code)
			}
		})
	}
}
