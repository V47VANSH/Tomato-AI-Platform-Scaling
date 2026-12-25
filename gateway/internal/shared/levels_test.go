package shared

import (
	"slices"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
)

func TestLevelsAreRememberedForAMonth(t *testing.T) {
	server := miniredis.RunT(t)
	redis := startGateway(t, server.Addr())
	note := func(level string, names ...string) {
		if err := redis.NoteLevel(t.Context(), names, level, 30*24*time.Hour); err != nil {
			t.Fatal(err)
		}
	}
	noted := func() []string {
		levels, err := redis.NotedLevels(t.Context(), []string{"monday", "nobody knows it"})
		if err != nil {
			t.Fatal(err)
		}
		slices.Sort(levels)
		return levels
	}

	note("restricted", "monday", "a text")
	note("confidential", "monday")
	if levels := noted(); !slices.Equal(levels, []string{"confidential", "restricted"}) {
		t.Errorf("got %v", levels)
	}
	server.FastForward(31 * 24 * time.Hour)
	if levels := noted(); len(levels) != 0 {
		t.Errorf("after a month it is still %v", levels)
	}
	server.Close()
	if _, err := redis.NotedLevels(t.Context(), []string{"monday"}); err == nil {
		t.Error("without Redis nobody can know it")
	}
}
