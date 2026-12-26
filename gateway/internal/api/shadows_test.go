package api

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/config"
)

const questionToUs = `{"model": "ours", "messages": [{"role": "user", "content": "Hello"}]}`

// withShadow lets model-two get a copy of every request to the route "ours".
func withShadow(t *testing.T) *world {
	t.Helper()
	world := newWorld(t)
	world.shadow = &config.ShadowDocument{Model: "model-two", Percent: 100}
	world.restart(Limits{Requests: 10, RequestsPerTeam: 10, BodyBytes: 1 << 20})
	return world
}

func TestNobodyWaitsForACopy(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t)
		world.two.first = func(ctx context.Context) error {
			time.Sleep(10 * second)
			return ctx.Err()
		}
		begin := time.Now()
		response := world.ask(questionToUs)
		if waited := time.Since(begin); response.Code != 200 || waited != 0 {
			t.Fatalf("the caller got %d after %v", response.Code, waited)
		}
		if live := world.traces.take(); len(live) != 1 || live[0].Kind != "live" {
			t.Fatalf("before the copy there are the traces %+v", live)
		}
		time.Sleep(10 * second)
		synctest.Wait()
		copies := world.traces.take()
		if len(copies) != 1 || copies[0].Kind != "shadow" || *copies[0].ServedModel != "model-two" {
			t.Errorf("the copy left the traces %+v", copies)
		}
		if strings.Contains(response.Body.String(), "model-two") {
			t.Error("the caller can see the copy")
		}
	})
}

// Of ten places, copies and evaluations together have a part. The next live request goes on without a copy.
func TestThereIsNoCopyWithoutASparePlace(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t)
		giveBack, isTaken := world.server.spare.Take(1)
		for ; isTaken; _, isTaken = world.server.spare.Take(1) {
		}
		if response := world.ask(questionToUs); response.Code != 200 {
			t.Errorf("the caller got %d", response.Code)
		}
		synctest.Wait()
		if traces := world.traces.take(); len(traces) != 1 {
			t.Errorf("there is a copy: %+v", traces)
		}

		giveBack()
		for range 2 { // the place is free again after each copy
			world.ask(questionToUs)
			synctest.Wait()
		}
		if traces := world.traces.take(); len(traces) != 4 {
			t.Errorf("two requests and their copies left %d traces", len(traces))
		}
	})
}

func TestStoppingEndsTheCopies(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t)
		world.two.first = func(ctx context.Context) error {
			<-ctx.Done()
			return ctx.Err()
		}
		world.ask(questionToUs)
		synctest.Wait()
		begin := time.Now()
		world.server.StopShadows()
		if waited := time.Since(begin); waited != 0 {
			t.Errorf("it took %v", waited)
		}
		if traces := world.traces.take(); len(traces) != 1 {
			t.Errorf("a copy without an answer left a trace: %+v", traces)
		}
	})
}

func TestACopyThatCrashesHurtsNobody(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := withShadow(t)
		world.two.first = func(context.Context) error { panic("a mistake of ours") }
		log := readLog(t)
		world.ask(questionToUs)
		synctest.Wait()
		if !strings.Contains(log.String(), "a copy of a request has crashed") {
			t.Errorf("the log says %s", log)
		}
		if response := world.ask(questionToUs); response.Code != 200 {
			t.Errorf("the next caller got %d", response.Code)
		}
		synctest.Wait()
	})
}
