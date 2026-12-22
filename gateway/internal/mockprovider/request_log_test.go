package mockprovider

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
)

const listAddress = "/mock/requests"

type requestList struct {
	Requests []receivedRequest `json:"requests"`
}

func readList(t *testing.T, provider http.Handler) []receivedRequest {
	t.Helper()
	list := readAs[requestList](t, send(provider, "GET", listAddress, ""))
	if list.Requests == nil {
		t.Fatal("the list is null, expected a list")
	}
	return list.Requests
}

func TestTheListIsEmptyAtFirst(t *testing.T) {
	if requests := readList(t, NewServer(noDelays)); len(requests) != 0 {
		t.Errorf("got %d requests", len(requests))
	}
}

func TestTheBodyIsKeptExactly(t *testing.T) {
	provider := NewServer(noDelays)
	// Unusual spaces, a field we do not know, and signs that a JSON writer would change.
	body := `{"model":  "mock-ok", "new_field": "<b>&</b>", "messages": [{"role": "user", "content": "नमस्ते"}]}`

	send(provider, "POST", chatAddress, body)

	requests := readList(t, provider)
	if len(requests) != 1 || requests[0].Body != body {
		t.Errorf("got %+v", requests)
	}
	if requests[0].ReceivedAt.IsZero() {
		t.Error("the time is missing")
	}
}

func TestRequestsThatFailAreListedToo(t *testing.T) {
	provider := NewServer(noDelays)
	for _, body := range []string{"not JSON", requestFor("mock-error-500", false), requestFor("no-such-model", false)} {
		send(provider, "POST", chatAddress, body)
	}

	if requests := readList(t, provider); len(requests) != 3 {
		t.Errorf("got %d requests, expected 3", len(requests))
	}
}

func TestTheKeyIsHidden(t *testing.T) {
	provider := NewServer(noDelays)
	request := httptest.NewRequest("POST", chatAddress, strings.NewReader(plainRequest))
	request.Header.Set("Authorization", "Bearer an-invented-key")
	request.Header.Set("X-Request-Id", "request-7")

	provider.ServeHTTP(httptest.NewRecorder(), request)

	answer := send(provider, "GET", listAddress, "")
	if strings.Contains(answer.Body.String(), "an-invented-key") {
		t.Error("the list shows the key")
	}
	headers := readList(t, provider)[0].Headers
	if headers["Authorization"] != "[hidden]" || headers["X-Request-Id"] != "request-7" {
		t.Errorf("wrong headers: %v", headers)
	}
}

func TestTheListCanBeCleared(t *testing.T) {
	provider := NewServer(noDelays)
	send(provider, "POST", chatAddress, plainRequest)

	if answer := send(provider, "DELETE", listAddress, ""); answer.Code != http.StatusNoContent {
		t.Errorf("status is %d, expected 204", answer.Code)
	}
	if requests := readList(t, provider); len(requests) != 0 {
		t.Errorf("%d requests are left", len(requests))
	}
}

// Run with "go test -race", this test also fails if the lock is forgotten anywhere.
func TestNoRequestIsLostWhenManyArriveAtOnce(t *testing.T) {
	provider := NewServer(noDelays)

	var callers sync.WaitGroup // waits until all goroutines are done, like asyncio.gather
	for range 100 {
		callers.Go(func() {
			send(provider, "POST", chatAddress, plainRequest)
			send(provider, "GET", listAddress, "")
		})
	}
	callers.Wait()

	if requests := readList(t, provider); len(requests) != 100 {
		t.Errorf("got %d requests, expected 100", len(requests))
	}
}
