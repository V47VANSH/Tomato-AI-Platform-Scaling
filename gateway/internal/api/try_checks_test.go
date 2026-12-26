package api

import (
	"fmt"
	"net/http"
	"strings"
	"testing"
)

func TestChecksAreTriedOnTexts(t *testing.T) {
	response := newWorld(t).send("POST", "/v1/guardrails/try", `{
		"checks": [
			{"kind": "secrets", "when_found": "hide"}, {"kind": "words", "when_found": "refuse", "values": ["basil"]},
			{"kind": "sql", "when_found": "note"}, {"kind": "web", "when_found": "refuse"}
		],
		"texts": [
			{"role": "user", "text": "The key is [SECRET]. Basil?"}, {"role": "system", "text": "DROP TABLE orders"},
			{"role": "call", "text": "run {\"sql\": \"DROP TABLE orders\"}"}, {"role": "answer", "text": "No."}
		]}`)
	const expected = `{"object":"guardrail.trial","found":[` +
		`{"text":0,"place":"question","kind":"secrets","action":"hide","count":1},` +
		`{"text":0,"place":"question","kind":"words","action":"refuse","count":1},` +
		`{"text":2,"place":"before_tool","kind":"sql","action":"note","count":1}],"not_tried":["web"]}`
	if response.Code != http.StatusOK || strings.TrimSpace(response.Body.String()) != expected {
		t.Errorf("got %d %s", response.Code, response.Body)
	}
}

func TestHowMuchCanBeTriedAtOnce(t *testing.T) {
	const check, text = `{"kind": "secrets", "when_found": "hide"}`, `{"role": "user", "text": "a"}`
	list := func(item string, count int) string { return strings.TrimSuffix(strings.Repeat(item+",", count), ",") }
	for _, test := range []struct{ checks, texts, status int }{
		{mostChecksToTry, mostTextsToTry, http.StatusOK},
		{mostChecksToTry + 1, 1, http.StatusBadRequest},
		{1, mostTextsToTry + 1, http.StatusBadRequest},
	} {
		body := fmt.Sprintf(`{"checks": [%s], "texts": [%s]}`, list(check, test.checks), list(text, test.texts))
		if response := newWorld(t).send("POST", "/v1/guardrails/try", body); response.Code != test.status {
			t.Errorf("%d checks and %d texts: got %d", test.checks, test.texts, response.Code)
		}
	}
	body := fmt.Sprintf(`{"checks": [%s, {"kind": "magic", "when_found": "note"}]}`, check)
	expectError(t, newWorld(t).send("POST", "/v1/guardrails/try", body), http.StatusBadRequest, "invalid_request", "Check 2 cannot be used")
}

func TestATrialThatIsRefused(t *testing.T) {
	for name, body := range map[string]string{
		"no JSON": "{", "an unknown kind": `{"checks": [{"kind": "magic", "when_found": "note"}]}`,
		"an unknown action":              `{"checks": [{"kind": "sql", "when_found": "explode"}]}`,
		"a pattern that nobody can read": `{"checks": [{"kind": "words", "when_found": "note", "patterns": ["(?=a)"]}]}`,
	} {
		if response := newWorld(t).send("POST", "/v1/guardrails/try", body); response.Code != http.StatusBadRequest {
			t.Errorf("%s: got %d %s", name, response.Code, response.Body)
		}
	}
	if response := newWorld(t).send("POST", "/v1/guardrails/try", "{}", "Authorization", "Bearer nobody"); response.Code != http.StatusUnauthorized {
		t.Errorf("a stranger got %d", response.Code)
	}
}
