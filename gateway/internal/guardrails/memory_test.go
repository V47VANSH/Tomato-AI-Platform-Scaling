package guardrails

import (
	"fmt"
	"os"
	"runtime"
	"testing"
	"time"
)

// mostMemory is far more than any test here needs. One planted mistake once took all the memory of a PC.
const mostMemory = 500 << 20 // 500 MB

// TestMain runs instead of the tests, and starts them. Meanwhile it watches the memory.
func TestMain(m *testing.M) {
	go func() {
		for range time.Tick(20 * time.Millisecond) {
			var memory runtime.MemStats
			runtime.ReadMemStats(&memory)
			if memory.HeapAlloc > mostMemory {
				fmt.Println("--- FAIL: the tests use more than 500 MB")
				os.Exit(1)
			}
		}
	}()
	os.Exit(m.Run())
}
