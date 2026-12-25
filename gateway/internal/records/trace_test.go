package records

import (
	"strings"
	"testing"
	"time"
)

func TestATraceFollowsTheContract(t *testing.T) {
	const id = "01890a5d-ac96-774b-bcce-b302099a8057"
	text, key, status, firstToken := "x", id, 200, 1.5
	full := Trace{
		Format: TraceFormat, RequestID: id, SessionID: &text, TeamID: id, KeyID: &key, ActorKind: "person", ActorID: id, Application: "x",
		Environment: "production", Kind: "live", Route: "default", Strategy: "direct", RequestedModel: "x", ServedProvider: &text, ServedModel: &text,
		StatusCode: 200, ErrorCode: &text, IsStream: true, CacheResult: "bypass", FallbackCount: 1,
		Attempts:   []Attempt{{Number: 1, Provider: "x", Model: "x", Outcome: "caller_left", StatusCode: &status, Breaker: "half_open", LatencyMs: 1}},
		Guardrails: []Finding{{Kind: "phone", Count: 1}, {Kind: "schema_repair", Count: 1}}, InputTokens: 1, OutputTokens: 1, Cost: 1,
		OverheadMs: 0.5, FirstTokenMs: &firstToken, TotalMs: 2, Request: []byte(`{}`), Response: []byte(`{}`), StartedAt: time.Now(),
		DataLevel: "confidential", Labels: map[string]string{"region": "south"},
	}
	sparse := Trace{
		Format: TraceFormat, RequestID: id, TeamID: id, ActorKind: "application", ActorID: id, Environment: "staging", Kind: "live",
		Strategy: "cheapest", CacheResult: "bypass", Attempts: []Attempt{}, Guardrails: []Finding{}, Request: []byte(`{}`), StartedAt: time.Now().UTC(),
		DataLevel: "internal", Labels: map[string]string{},
	}
	expectContract(t, "trace.v1.schema.json", map[string]any{"with everything": full, "with the least": sparse})
}

// A caller may send any letter. One that the database refuses must not cost us the trace.
func TestLettersThatPostgresRefuses(t *testing.T) {
	for sent, expected := range map[string]string{
		`"a\u0000b"`:     `"a\ufffdb"`,
		`"\u0000\u0000"`: `"\ufffd\ufffd"`,
		`"\\u0000"`:      `"\\u0000"`, // somebody writes about this letter
		`"\\\u0000"`:     `"\\\ufffd"`,
		`"\"\u0000\n"`:   `"\"\ufffd\n"`,
		"\"\xff\"":       "\"\ufffd\"",
		`"\ud800"`:       "\"\ufffd\"",
	} {
		line, err := Trace{Request: []byte(`{"x":` + sent + `}`)}.Line()
		if err != nil {
			t.Errorf("%s: %v", sent, err)
			continue
		}
		if _, rest, _ := strings.Cut(string(line), `"request_redacted":{"x":`); !strings.HasPrefix(rest, expected+"}") {
			t.Errorf("%s: got %s", sent, rest)
		}
	}
}
