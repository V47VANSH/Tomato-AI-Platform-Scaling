// Package memoryguard ends a test that uses too much memory. Only tests import it: import _ ".../internal/memoryguard".
//
// It is a package because Go starts imported packages first. A mistake in guardrails once filled the memory of a PC while
// its lists of words were prepared, before any test or TestMain had begun.
package memoryguard

import (
	"fmt"
	"os"
	"runtime"
	"time"
)

// mostMemory is far more than any test needs. The largest one takes 75 MB.
const mostMemory = 500 << 20 // 500 MB

// Go calls init by itself.
func init() {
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
}
