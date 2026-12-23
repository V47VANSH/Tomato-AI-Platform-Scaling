package pipeline

import (
	"fmt"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/providers"
)

func TestTheOthersAreToldOnce(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		var told []string
		world.pipeline.TellOthers(func(model string, wait time.Duration) {
			told = append(told, fmt.Sprint(model, " for ", wait))
		})
		world.says("a", fails(providers.TooSlow))
		for range 7 {
			world.ask(world.question("team", "auto"))
		}
		if fmt.Sprint(told) != "[a for 30s]" {
			t.Errorf("told: %v", told)
		}
	})
}

func TestChaosIsNotToldToOthers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.pipeline.TellOthers(func(model string, _ time.Duration) { t.Errorf("told about %s", model) })
		question := world.question("team", "auto")
		question.FailingProvider = "p-a"
		for range 6 {
			world.ask(question)
		}
		if answer, _ := world.ask(question); results(answer) != "a:skipped b:answered" {
			t.Errorf("the breaker did not open: %q", results(answer))
		}
	})
}

func TestWhatAnotherGatewayFoundOut(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		world := newWorld(t)
		world.pipeline.TellOthers(func(model string, _ time.Duration) { t.Errorf("told again about %s", model) })
		world.pipeline.HearBroken("a", 30*time.Second)
		if answer, _ := world.ask(world.question("team", "auto")); results(answer) != "a:skipped b:answered" {
			t.Errorf("right after the message: %q", results(answer))
		}
		time.Sleep(30 * time.Second)
		if answer, _ := world.ask(world.question("team", "auto")); results(answer) != "a:answered" {
			t.Errorf("after the wait: %q", results(answer))
		}
	})
}
