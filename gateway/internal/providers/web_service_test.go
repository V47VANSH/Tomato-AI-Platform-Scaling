package providers

import (
	"errors"
	"net/http"
	"slices"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

func search(t *testing.T, connection *pretendConnection, account Account, call *chat.Call) (chat.Completion, error) {
	t.Helper()
	account.Name, account.BaseURL = "groq", "https://service.example/api"
	service := NewWebService(account, &http.Client{Transport: connection})
	return service.Work(t.Context(), chat.Request{Model: "POST /search/", Call: call})
}

func TestWhatAWebServiceReceives(t *testing.T) {
	connection := saying("found")
	connection.status, connection.header = http.StatusCreated, http.Header{"Content-Type": {"text/csv"}}
	account := Account{Key: "invented-key", Headers: map[string]string{"X-Region": "south"}}
	call := chat.Call{Rest: "food", Query: "page=2", ContentType: "application/json", Accept: "text/csv", Body: []byte(`{"q":1}`)}
	answer, err := search(t, connection, account, &call)
	if err != nil {
		t.Fatal(err)
	}
	if reply := answer.Reply; reply.Status != http.StatusCreated || reply.ContentType != "text/csv" || string(reply.Body) != "found" {
		t.Errorf("the caller gets %+v", reply)
	}

	asked := connection.asked
	if got := asked.Method + " " + asked.URL.String(); got != "POST https://service.example/api/search/food?page=2" {
		t.Errorf("asked %s", got)
	}
	expected := http.Header{
		"Content-Type": {"application/json"}, "Accept": {"text/csv"}, "User-Agent": {"llm-gateway/1.0"},
		"Authorization": {"Bearer invented-key"}, "X-Region": {"south"},
	}
	for name := range asked.Header {
		if !slices.Equal(asked.Header[name], expected[name]) {
			t.Errorf("the header %s is %q", name, asked.Header[name])
		}
	}
	if len(asked.Header) != len(expected) || connection.askedBody != `{"q":1}` {
		t.Errorf("sent %v and %q", asked.Header, connection.askedBody)
	}
}

func TestACallWithNothingToAddAddsNothing(t *testing.T) {
	connection := saying("")
	if _, err := search(t, connection, Account{}, &chat.Call{}); err != nil {
		t.Fatal(err)
	}
	if address := connection.asked.URL.String(); address != "https://service.example/api/search/" {
		t.Errorf("asked %s", address)
	}
	if header := connection.asked.Header; len(header) != 1 || header.Get("User-Agent") == "" {
		t.Errorf("sent %v", header)
	}
}

func TestWhichAnswersOfAServiceAreForTheCaller(t *testing.T) {
	for status, kind := range map[int]FailureKind{
		200: "", 204: "", 299: "", 400: "", 404: "", 409: "", 422: "",
		300: OurMistake, 302: OurMistake, 399: OurMistake, 401: OurMistake, 402: OurMistake, 403: OurMistake, 407: OurMistake,
		408: ServerError, 500: ServerError, 503: ServerError, 429: RateLimited,
	} {
		connection := saying("text")
		connection.status, connection.header = status, http.Header{"Retry-After": {"7"}}
		answer, err := search(t, connection, Account{}, &chat.Call{})
		if kind == "" {
			if err != nil || answer.Reply.Status != status {
				t.Errorf("%d: got %v, %v", status, answer.Reply, err)
			}
			continue
		}
		if failure := expectFailure(t, err, kind); failure.Status != status || failure.RetryAfter != 7*time.Second {
			t.Errorf("%d: got %+v", status, failure)
		}
	}
}

func TestTheLargestReplyOfAService(t *testing.T) {
	if answer, err := search(t, saying(strings.Repeat("a", largestReply)), Account{}, &chat.Call{}); err != nil || len(answer.Reply.Body) != largestReply {
		t.Errorf("10 MB are allowed, got %v", err)
	}
	_, err := search(t, saying(strings.Repeat("a", largestReply+1)), Account{}, &chat.Call{})
	expectFailure(t, err, CallersMistake)
}

func TestAServiceThatDoesNotAnswer(t *testing.T) {
	cases := []struct {
		name       string
		connection *pretendConnection
		takes      time.Duration
		kind       FailureKind // empty if it works
	}{
		{"just in time", &pretendConnection{untilHead: time.Minute - time.Millisecond}, time.Minute - time.Millisecond, ""},
		{"too late", &pretendConnection{untilHead: time.Minute + time.Millisecond}, time.Minute, TimedOut},
		{"does not end", &pretendConnection{parts: []part{{text: "a"}, {wait: time.Hour}}}, time.Minute, TimedOut},
		{"no connection", &pretendConnection{fails: errors.New("refused")}, 0, Unreachable},
		{"breaks off", &pretendConnection{parts: []part{{text: "a"}, {err: errors.New("reset")}}}, 0, BrokenAnswer},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				begin := time.Now()
				_, err := search(t, test.connection, Account{}, &chat.Call{})
				if took := time.Since(begin); took != test.takes {
					t.Errorf("took %s, expected %s", took, test.takes)
				}
				if test.kind != "" {
					expectFailure(t, err, test.kind)
				} else if err != nil {
					t.Error(err)
				}
			})
		})
	}
}

func TestWhatIsNoCall(t *testing.T) {
	connection := saying("")
	service := NewWebService(Account{Name: "groq", BaseURL: "https://service.example"}, &http.Client{Transport: connection})
	for _, request := range []chat.Request{{Model: "POST /search"}, {Model: "a-model", Call: &chat.Call{}}, {Model: "POST /search", Call: &chat.Call{Rest: "\x00"}}} {
		_, err := service.Work(t.Context(), request)
		expectFailure(t, err, OurMistake)
	}
	_, err := service.Stream(t.Context(), question(t))
	expectFailure(t, err, OurMistake)
	if connection.asked != nil {
		t.Error("the service was asked")
	}
}
