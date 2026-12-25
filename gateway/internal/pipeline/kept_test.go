package pipeline

import (
	"testing"
	"testing/synctest"
)

// Where the text is not kept, the trace still says everything else.
func TestATraceWithoutText(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.document.Keys[0].KeepsTexts = false
		answer, problem := world.ask(world.question("team", "auto"))
		if problem != nil {
			t.Fatal(problem)
		}
		answer.Finish(t.Context())
		trace := answer.Trace()
		if string(trace.Request) != "{}" || trace.Response != nil {
			t.Errorf("the texts are %s and %s", trace.Request, trace.Response)
		}
		if trace.ServedModel == nil || trace.InputTokens == 0 {
			t.Errorf("who answered, and how much it was, is missing: %+v", trace)
		}
	})
}
