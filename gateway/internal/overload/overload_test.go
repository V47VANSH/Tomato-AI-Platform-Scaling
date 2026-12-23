package overload

import (
	"sync"
	"sync/atomic"
	"testing"
)

func TestALimitIsUsedToTheLastPieceAndNotFurther(t *testing.T) {
	limit := NewLimit(10)
	giveBack, isTaken := limit.Take(7)
	if !isTaken || limit.Used() != 7 {
		t.Fatalf("7 of 10: %t, used %d", isTaken, limit.Used())
	}
	if _, isTaken := limit.Take(4); isTaken {
		t.Error("11 of 10 were handed out")
	}
	if _, isTaken := limit.Take(3); !isTaken {
		t.Error("the last 3 were refused")
	}
	giveBack()
	giveBack() // must not count twice
	if limit.Used() != 3 {
		t.Errorf("%d are used, expected 3", limit.Used())
	}
}

func TestEachNameHasItsOwnShare(t *testing.T) {
	shares := NewShares(2)
	first, _ := shares.Take("team-a")
	if _, isTaken := shares.Take("team-a"); !isTaken {
		t.Error("the second place was refused")
	}
	if _, isTaken := shares.Take("team-a"); isTaken {
		t.Error("a third place was handed out")
	}
	if _, isTaken := shares.Take("team-b"); !isTaken {
		t.Error("another team has to suffer for it")
	}
	first()
	first()
	if _, isTaken := shares.Take("team-a"); !isTaken {
		t.Error("the free place was refused")
	}
	if _, isTaken := shares.Take("team-a"); isTaken {
		t.Error("giving back twice made a second place")
	}
}

func TestANameWithoutPlacesIsForgotten(t *testing.T) {
	shares := NewShares(2)
	first, _ := shares.Take("team-a")
	second, _ := shares.Take("team-a")
	first()
	if len(shares.used) != 1 {
		t.Error("a team that still uses a place was forgotten")
	}
	second()
	if len(shares.used) != 0 {
		t.Errorf("still in memory: %v", shares.used)
	}
}

func TestManyAtOnceNeverGetMoreThanThereIs(t *testing.T) {
	limit, shares := NewLimit(5), NewShares(5)
	var atOnce, most atomic.Int64
	var callers sync.WaitGroup
	for range 200 {
		callers.Go(func() {
			for range 100 {
				place, isTaken := limit.Take(1)
				if !isTaken {
					continue
				}
				share, isTaken := shares.Take("team")
				if !isTaken {
					t.Error("there is a place but no share")
				}
				now := atOnce.Add(1)
				for seen := most.Load(); now > seen && !most.CompareAndSwap(seen, now); seen = most.Load() {
				}
				atOnce.Add(-1)
				share()
				place()
			}
		})
	}
	callers.Wait()
	if most.Load() > 5 || limit.Used() != 0 || len(shares.used) != 0 {
		t.Errorf("%d at once; in the end %d and %v are used", most.Load(), limit.Used(), shares.used)
	}
}
