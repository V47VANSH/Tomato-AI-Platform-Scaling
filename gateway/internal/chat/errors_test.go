package chat

import (
	"encoding/json/v2"
	"testing"
	"time"
)

func TestEachErrorAsTheCallerSeesIt(t *testing.T) {
	cases := []struct {
		problem *Error
		status  int
		body    string
	}{
		{InvalidRequest("model", "Wrong."), 400,
			`{"error":{"message":"Wrong.","type":"invalid_request_error","param":"model","code":"invalid_request"}}`},
		{InvalidRequest("", "Wrong."), 400,
			`{"error":{"message":"Wrong.","type":"invalid_request_error","param":null,"code":"invalid_request"}}`},
		{InvalidKey(), 401,
			`{"error":{"message":"The API key is missing, wrong, expired or revoked. Send it as \"Authorization: Bearer <key>\".","type":"authentication_error","param":null,"code":"invalid_api_key"}}`},
		{PermissionDenied("No."), 403,
			`{"error":{"message":"No.","type":"permission_error","param":null,"code":"permission_denied"}}`},
		{&Error{Status: 429, Code: "rate_limit_exceeded", Message: "Slow down."}, 429,
			`{"error":{"message":"Slow down.","type":"rate_limit_error","param":null,"code":"rate_limit_exceeded"}}`},
		{&Error{Status: 500, Code: "x", Message: "Ours."}, 500,
			`{"error":{"message":"Ours.","type":"server_error","param":null,"code":"x"}}`},
		{AllProvidersFailed(time.Second), 503,
			`{"error":{"message":"No provider could answer. Please try again.","type":"server_error","param":null,"code":"all_providers_failed"}}`},
		{Unavailable("Full.", time.Second), 503,
			`{"error":{"message":"Full.","type":"server_error","param":null,"code":"service_unavailable"}}`},
	}
	for _, testCase := range cases {
		t.Run(testCase.problem.Error(), func(t *testing.T) {
			if testCase.problem.Status != testCase.status {
				t.Errorf("status is %d, expected %d", testCase.problem.Status, testCase.status)
			}
			written, err := json.Marshal(testCase.problem.Body())
			if err != nil {
				t.Fatal(err)
			}
			expectSameJSON(t, string(written), testCase.body)
		})
	}
}

func TestTheTimeToWaitIsKept(t *testing.T) {
	for _, problem := range []*Error{AllProvidersFailed(7 * time.Second), Unavailable("Full.", 7*time.Second)} {
		if problem.RetryAfter != 7*time.Second {
			t.Errorf("%s: RetryAfter is %s", problem.Code, problem.RetryAfter)
		}
	}
}
