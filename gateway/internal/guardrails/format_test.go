package guardrails

import (
	"fmt"
	"slices"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/chat"
)

// demand makes a request with this "response_format".
func demand(t *testing.T, format string) chat.Request {
	t.Helper()
	return readRequest(t, `{"model":"auto","messages":[{"role":"user","content":"hi"}],"response_format":`+format+`}`)
}

func demandSchema(t *testing.T, schema string) chat.Request {
	t.Helper()
	return demand(t, `{"type":"json_schema","json_schema":{"name":"answer","strict":true,"schema":`+schema+`}}`)
}

func readFormat(t *testing.T, request chat.Request) *Format {
	t.Helper()
	format, problem := ReadFormat(request)
	if problem != nil {
		t.Fatal(problem)
	}
	return format
}

// check is for tests in which the work stays within its limit.
func check(t *testing.T, format *Format, answer string) []string {
	t.Helper()
	problems, tooMuch := format.Check(answer)
	if tooMuch != nil {
		t.Fatal(tooMuch)
	}
	return problems
}

func TestWithoutADemandThereIsNoFormat(t *testing.T) {
	for _, request := range []chat.Request{readRequest(t, userSays(`"hi"`)), demand(t, `{"type":"text"}`)} {
		if readFormat(t, request) != nil {
			t.Error("the answer would be checked")
		}
	}
}

const order = `{
	"type": "object", "required": ["id", "items"], "additionalProperties": false,
	"properties": {
		"id": {"type": "integer"},
		"items": {"type": "array", "items": {"$ref": "#/$defs/item"}}
	},
	"$defs": {"item": {"type": "object", "properties": {"price": {"type": "number", "minimum": 0}}}}
}`

func TestAnAnswerIsCheckedAgainstTheSchema(t *testing.T) {
	format := readFormat(t, demandSchema(t, order))
	cases := []struct {
		name, answer string
		expected     []string
	}{
		{"right", `{"id": 1, "items": [{"price": 2.5}]}`, nil},
		{"right, with space around it", " \n{\"id\": 1, \"items\": []}\n", nil},
		{"a field is missing", `{"id": 1}`, []string{"at /: missing property 'items'"}},
		{"a wrong type, deep inside", `{"id": 1, "items": [{"price": 1}, {"price": "2"}]}`, []string{"at /items/1/price: got string, want number"}},
		{"two problems", `{"id": "1", "items": [{"price": -1}]}`, []string{"at /id: got string, want integer", "at /items/0/price: minimum: got -1, want 0"}},
		{"a field too many", `{"id": 1, "items": [], "x": 1}`, []string{"at /: additional properties 'x' not allowed"}},
		{"no JSON", `Here is your order: {"id": 1}`, []string{"it is not valid JSON"}},
		{"cut off", `{"id": 1, "items": [`, []string{"it is not valid JSON"}},
		{"text behind the JSON", `{"id": 1, "items": []} Enjoy!`, []string{"it is not valid JSON"}},
		{"empty", "", []string{"it is not valid JSON"}},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			problems := check(t, format, testCase.answer)
			slices.Sort(problems) // the library goes through the fields in no fixed order
			if !slices.Equal(problems, testCase.expected) {
				t.Errorf("got %q, not %q", problems, testCase.expected)
			}
		})
	}
}

func TestAnyJSONObject(t *testing.T) {
	format := readFormat(t, demand(t, `{"type":"json_object"}`))
	if problems := check(t, format, `{"a": 1}`); problems != nil {
		t.Errorf("an object is refused: %q", problems)
	}
	for _, answer := range []string{`[1]`, `"text"`, `text`} {
		if check(t, format, answer) == nil {
			t.Errorf("%s is accepted", answer)
		}
	}
}

func TestOnlyTheFirstProblemsAreListed(t *testing.T) {
	format := readFormat(t, demandSchema(t, `{"type":"array","items":{"type":"integer"}}`))
	if problems := check(t, format, `["`+strings.Repeat(`x","`, 30)+`x"]`); len(problems) != mostProblems {
		t.Errorf("got %d problems", len(problems))
	}
}

func TestASchemaThatCannotBeUsedIsTheCallersMistake(t *testing.T) {
	cases := map[string]string{
		"no schema":                      `{"type":"json_schema"}`,
		"no schema inside":               `{"type":"json_schema","json_schema":{"name":"x"}}`,
		"the wrong type":                 `{"type":"json_schema","json_schema":"x"}`,
		"an unknown type":                `{"type":"json_schema","json_schema":{"schema":{"type":"thing"}}}`,
		"a broken pattern":               `{"type":"json_schema","json_schema":{"schema":{"pattern":"("}}}`,
		"a missing part":                 `{"type":"json_schema","json_schema":{"schema":{"$ref":"#/$defs/none"}}}`,
		"patterns that need much memory": `{"type":"json_schema","json_schema":{"schema":{"pattern":"` + strings.Repeat("(a{1,1000})", 30) + `"}}}`,
		"a file of ours":                 `{"type":"json_schema","json_schema":{"schema":{"$ref":"file:///etc/passwd"}}}`,
		"an address in our house":        `{"type":"json_schema","json_schema":{"schema":{"$ref":"http://control-plane:8001/x"}}}`,
	}
	for name, format := range cases {
		t.Run(name, func(t *testing.T) {
			_, problem := ReadFormat(demand(t, format))
			if problem == nil || problem.Status != 400 || problem.Param != schemaField {
				t.Fatalf("got %+v", problem)
			}
			if strings.Contains(problem.Message, "passwd") || strings.Contains(problem.Message, "control-plane") {
				t.Errorf("the message says too much: %s", problem.Message)
			}
		})
	}
}

func TestAMissingSchemaIsCalledMissing(t *testing.T) {
	for _, format := range []string{`{"type":"json_schema"}`, `{"type":"json_schema","json_schema":{"name":"x"}}`} {
		if _, problem := ReadFormat(demand(t, format)); problem == nil || !strings.Contains(problem.Message, "is missing") {
			t.Errorf("%s: got %+v", format, problem)
		}
	}
}

// Each level asks the next one twice. With 40 levels, one request would keep a processor busy for days.
func TestAFewLinesOfSchemaCannotKeepUsBusy(t *testing.T) {
	var levels strings.Builder
	for level := range 40 {
		fmt.Fprintf(&levels, `"d%d":{"allOf":[{"$ref":"#/$defs/d%d"},{"$ref":"#/$defs/d%d"}]},`, level, level+1, level+1)
	}
	doubling := `"$ref":"#/$defs/d0","$defs":{` + levels.String() + `"d40":{"type":"object"}}`
	oldDoubling := `"$schema":"http://json-schema.org/draft-07/schema#","allOf":[{"$ref":"#/$defs/d0"}],"$defs":{` + levels.String() + `"d40":{"type":"object"}}`
	cases := []struct{ name, schema, answer string }{
		{"doubled in the schema", `{` + doubling + `}`, `{}`},
		{"in an older kind of schema", `{` + oldDoubling + `}`, `{}`},
		{"doubled by each level of the answer", `{"allOf":[{"properties":{"c":{"$ref":"#"}}},{"properties":{"c":{"$ref":"#"}}}]}`,
			strings.Repeat(`{"c":`, 40) + "1" + strings.Repeat("}", 40)},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			format := readFormat(t, demandSchema(t, testCase.schema))
			begin := time.Now()
			_, tooMuch := format.Check(testCase.answer)
			if tooMuch == nil || tooMuch.Status != 400 || tooMuch.Param != schemaField {
				t.Errorf("got %+v", tooMuch)
			}
			if took := time.Since(begin); took > 3*time.Second {
				t.Errorf("it took %s", took)
			}
		})
	}
}

func TestHowLongAndDeepASchemaMayBe(t *testing.T) {
	long := func(bytes int) string { return `{"title":"` + strings.Repeat("x", bytes-len(`{"title":""}`)) + `"}` }
	for _, testCase := range []struct {
		name, schema string
		isRefused    bool
	}{
		{"the longest", long(longestSchema), false},
		{"a byte longer", long(longestSchema + 1), true},
		{"the deepest", strings.Repeat(`{"not":`, mostLevels-1) + "{}" + strings.Repeat("}", mostLevels-1), false},
		{"a level deeper", strings.Repeat(`{"not":`, mostLevels) + "{}" + strings.Repeat("}", mostLevels), true},
	} {
		if _, problem := ReadFormat(demandSchema(t, testCase.schema)); (problem != nil) != testCase.isRefused {
			t.Errorf("%s: got %+v", testCase.name, problem)
		}
	}
}

func TestAnAnswerMayNotBeTooDeep(t *testing.T) {
	format := readFormat(t, demandSchema(t, `{}`))
	for _, brackets := range [][2]string{{"[", "]"}, {`{"a":`, "}"}} {
		nested := func(levels int) string {
			return strings.Repeat(brackets[0], levels) + "1" + strings.Repeat(brackets[1], levels)
		}
		if problems := check(t, format, nested(mostLevels)); problems != nil {
			t.Errorf("the deepest: %q", problems)
		}
		if problems := check(t, format, nested(mostLevels+1)); !slices.Equal(problems, []string{"it has more than 100 levels"}) {
			t.Errorf("a level deeper: %q", problems)
		}
	}
}

func TestOneCheckAtATimeForEachCore(t *testing.T) {
	format := readFormat(t, demandSchema(t, `{}`))
	var giveBack []func()
	for range cap(turns) {
		giveBack = append(giveBack, takeTurn())
	}
	finished := make(chan struct{})
	go func() {
		_, _ = format.Check("1")
		close(finished)
	}()
	select {
	case <-finished:
		t.Error("it did not wait")
	case <-time.After(50 * time.Millisecond):
	}
	for _, give := range giveBack {
		give()
	}
	<-finished
	if len(turns) != 0 {
		t.Errorf("%d places were not given back", len(turns))
	}
}

func TestALargeButHonestAnswerIsChecked(t *testing.T) {
	format := readFormat(t, demandSchema(t, order))
	answer := `{"id": 1, "items": [` + strings.Repeat(`{"price": 2.5},`, 10_000) + `{"price": 1}]}`
	for range 2 { // the second answer is the repaired one, and must have the whole limit again
		if problems := check(t, format, answer); problems != nil {
			t.Fatalf("got %q", problems)
		}
	}
}

func TestAMessageNeverNamesOurFolders(t *testing.T) {
	format := readFormat(t, demandSchema(t, `{"allOf":[{"$ref":"#"}]}`)) // goes round in a circle
	problems := check(t, format, `{}`)
	if len(problems) != 1 || strings.Contains(problems[0], "file:") || strings.Contains(problems[0], "gateway") {
		t.Errorf("got %q", problems)
	}
}

// A schema that refers to itself is allowed, for trees. It must not make us search for ever.
func TestASchemaMayReferToItself(t *testing.T) {
	format := readFormat(t, demandSchema(t, `{"type":"object","properties":{"child":{"$ref":"#"}},"additionalProperties":false}`))
	if problems := check(t, format, `{"child":{"child":{}}}`); problems != nil {
		t.Errorf("got %q", problems)
	}
	if problems := check(t, format, `{"child":{"child":{"x":1}}}`); len(problems) != 1 {
		t.Errorf("got %q", problems)
	}
}
