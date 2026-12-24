package guardrails

import (
	"errors"
	"runtime"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

// mostSteps is how many parts of schema and answer are compared for one answer, about a tenth of a second and 20 MB.
// A list with 10,000 rows needs 30,000 steps.
const mostSteps = 100_000

// mostLevels is how deep lists and objects may be inside each other. The library keeps the whole way to each problem, so
// an answer with 9,000 levels took 2 GB.
const mostLevels = 100

var errTooMuchWork = errors.New("the check took too many steps")

// workLimit stops a check that would not end. The caller writes the schema, and a few lines can ask for more steps than
// there are seconds in a year: each part asks the next one twice.
//
// The library has no limit of its own. But it lets us add words to the language of schemas, and asks at every step whether
// one of them is there. We never have a word, and only count the questions.
type workLimit struct {
	steps int
}

func (work *workLimit) asVocabulary() *jsonschema.Vocabulary {
	compile := func(*jsonschema.CompilerContext, map[string]any) (jsonschema.SchemaExt, error) { return work, nil }
	return &jsonschema.Vocabulary{URL: "schema:///count-the-steps", Compile: compile}
}

// Validate is part of the library's interface for new words. It cannot return an error that stops the check, so it uses
// panic, which is like an exception in Python. limit catches it.
func (work *workLimit) Validate(*jsonschema.ValidatorContext, any) {
	work.steps++
	if work.steps > mostSteps {
		panic(errTooMuchWork)
	}
}

// limit runs a check with a new limit.
func (work *workLimit) limit(check func() error) (err error) {
	work.steps = 0
	defer func() {
		// recover returns what was given to panic, or nil. Any other panic is a real fault and goes on.
		if reason := recover(); reason != nil {
			if reason != errTooMuchWork {
				panic(reason)
			}
			err = errTooMuchWork
		}
	}()
	return check()
}

// isTooDeep says whether a document has more levels than allowed.
func isTooDeep(document any, allowed int) bool {
	var inner []any
	switch document := document.(type) {
	case map[string]any:
		for _, value := range document {
			inner = append(inner, value)
		}
	case []any:
		inner = document
	default:
		return false // a text or a number has no levels
	}
	if allowed == 0 {
		return true
	}
	for _, value := range inner {
		if isTooDeep(value, allowed-1) {
			return true
		}
	}
	return false
}

// turns has one place for each processor core. Schemas are pure calculation: more at once would not be ready earlier, and
// only need more memory.
var turns = make(chan struct{}, runtime.GOMAXPROCS(0))

// takeTurn waits for a place and returns the function that gives it back.
func takeTurn() (giveBack func()) {
	turns <- struct{}{}
	return func() { <-turns }
}
