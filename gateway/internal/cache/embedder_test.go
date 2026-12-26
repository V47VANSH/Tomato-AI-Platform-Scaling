package cache

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"slices"
	"testing"
)

func TestWhatTheEmbedderIsAsked(t *testing.T) {
	status, reply, asked := http.StatusOK, "", ""
	server := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		body, _ := io.ReadAll(request.Body)
		asked = request.URL.Path + " " + string(body)
		response.WriteHeader(status)
		_, _ = io.WriteString(response, reply)
	}))
	defer server.Close()
	embedder := &Embedder{Address: server.URL, Client: server.Client()}

	reply = `{"vectors": [[0.5, -1]]}`
	if vector, err := embedder.Embed(t.Context(), "Open?"); err != nil || !slices.Equal(vector, []float32{0.5, -1}) {
		t.Errorf("got %v, %v", vector, err)
	}
	if asked != `/embed {"kind":"question","texts":["Open?"]}` && asked != `/embed {"texts":["Open?"],"kind":"question"}` {
		t.Errorf("asked %s", asked)
	}
	reply = `{"same": 0.95}`
	if sure, err := embedder.Compare(t.Context(), "Open?", "Are you open?"); err != nil || sure != 0.95 {
		t.Errorf("got %v, %v", sure, err)
	}
	if asked != `/compare {"question":"Open?","other":"Are you open?"}` && asked != `/compare {"other":"Are you open?","question":"Open?"}` {
		t.Errorf("asked %s", asked)
	}

	// A wrong answer must never become a wrong hit.
	for name, test := range map[string]struct {
		status int
		reply  string
	}{
		"nothing": {200, `{}`}, "no JSON": {200, `<html>`}, "an error": {503, `{"vectors": [[1]], "same": 1}`},
		"one too few": {200, `{"vectors": [], "same": null}`}, "one too many": {200, `{"vectors": [[1], [1]], "same": [1, 1]}`},
	} {
		status, reply = test.status, test.reply
		if vector, err := embedder.Embed(t.Context(), "Open?"); err == nil {
			t.Errorf("%s: got %v", name, vector)
		}
		if sure, err := embedder.Compare(t.Context(), "Open?", "a"); err == nil {
			t.Errorf("%s: got %v", name, sure)
		}
	}
	server.Close()
	if _, err := embedder.Embed(context.Background(), "Open?"); err == nil {
		t.Error("nobody is there")
	}
	if _, err := (&Embedder{Address: "http://a b", Client: server.Client()}).Embed(t.Context(), "Open?"); err == nil {
		t.Error("that is no address")
	}
}

func TestNumbersForTheDatabase(t *testing.T) {
	for expected, numbers := range map[string][]float32{"[]": nil, "[0.1]": {0.1}, "[0.125,-2,3e-10]": {0.125, -2, 3e-10}} {
		if got := writeVector(numbers); got != expected {
			t.Errorf("got %s, expected %s", got, expected)
		}
	}
}
