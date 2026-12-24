// Package journal writes down on our own disk what each request reserved and what it used.
//
// Redis has the same, but can lose what it has just confirmed. Then we would have spent money that no record shows
// (docs/decisions/0022). While Redis is down, the journal is the only copy.
package journal

import (
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"sync"
	"time"
	"uuid"
)

const (
	// writeEvery is how much we lose at most if the computer stops.
	writeEvery = 200 * time.Millisecond

	// mostWaiting is for lines that the disk has not taken yet: about 20,000 of them. It only fills up if the disk fails.
	mostWaiting = 8 << 20 // 8 MB

	// A file ends after this time or size, so that old ones can be deleted while we go on.
	longestFile = 5 * time.Minute
	largestFile = 16 << 20 // 16 MB
)

// Journal is one gateway's own book. Any number of requests may write at the same time.
type Journal struct {
	folder string

	// lock protects the three fields below it.
	lock      sync.Mutex
	waiting   []byte
	lost      int
	writingTo string // the name of the file

	// Only the goroutine of write uses these.
	file      *os.File // nil if a new one is needed
	size      int
	begun     time.Time
	isFailing bool

	stop    chan struct{}
	stopped chan struct{}
}

// Open begins a new file in the folder, and leaves the files of earlier runs as they are. It fails if the folder cannot
// be used: better to learn this at the start than with the first money.
func Open(folder string) (*Journal, error) {
	if err := os.MkdirAll(folder, 0o700); err != nil { // 0o700: nobody but us
		return nil, err
	}
	journal := &Journal{folder: folder, stop: make(chan struct{}), stopped: make(chan struct{})}
	if err := journal.beginFile(); err != nil {
		return nil, err
	}
	go journal.write()
	return journal, nil
}

// Add takes an entry and never waits for the disk.
func (journal *Journal) Add(entry Entry) {
	line, err := entry.line()
	if err != nil {
		slog.Error("a usage record is not valid JSON", "request_id", entry.Request, "error", err)
		return
	}
	journal.lock.Lock()
	defer journal.lock.Unlock()
	if len(journal.waiting)+len(line) > mostWaiting {
		journal.lost++
		return
	}
	journal.waiting = append(journal.waiting, line...)
}

// Close writes the last lines. Call it when no request is open any more.
func (journal *Journal) Close() {
	close(journal.stop)
	<-journal.stopped
}

// write runs beside the requests until Close.
func (journal *Journal) write() {
	defer close(journal.stopped)
	next := time.NewTicker(writeEvery)
	defer next.Stop()
	for {
		select {
		case <-next.C:
			journal.writeWaiting()
		case <-journal.stop:
			journal.writeWaiting()
			journal.endFile()
			return
		}
	}
}

// writeWaiting brings the waiting lines to the disk. If that fails, they wait for the next time.
func (journal *Journal) writeWaiting() {
	journal.lock.Lock()
	lines, lost := journal.waiting, journal.lost
	journal.lock.Unlock()
	if journal.isFileFull() {
		journal.endFile() // also when nobody writes any more, because only an ended file is compared with the ledger
	}
	if len(lines) == 0 {
		return
	}

	if err := journal.writeToFile(lines); err != nil {
		// Half a line may be in the file now. So the next attempt begins a new one, with all lines again. To have a line twice
		// does no harm, because the ledger takes each request only once.
		journal.endFile()
		if !journal.isFailing { // said once, and not five times a second
			slog.Error("usage cannot be written to our disk", "error", err)
		}
		journal.isFailing = true
		return
	}

	journal.lock.Lock()
	// Others may have added lines meanwhile. A copy, because a part of the old one would keep all of it in memory.
	journal.waiting = append([]byte(nil), journal.waiting[len(lines):]...)
	journal.lost -= lost
	journal.lock.Unlock()
	if lost > 0 {
		slog.Error("usage was lost, because our disk failed for too long", "entries", lost)
	}
	if journal.isFailing {
		slog.Info("usage is written to our disk again")
	}
	journal.isFailing = false
}

// isFileFull is never true for a file without a line, so that a quiet gateway does not make one every five minutes.
func (journal *Journal) isFileFull() bool {
	return journal.file != nil && journal.size > 0 && (journal.size >= largestFile || time.Since(journal.begun) >= longestFile)
}

func (journal *Journal) writeToFile(lines []byte) error {
	if journal.file == nil {
		if err := journal.beginFile(); err != nil {
			return err
		}
	}
	if _, err := journal.file.Write(lines); err != nil {
		return err
	}
	journal.size += len(lines)
	return journal.file.Sync() // until then, the lines may only be in the memory of the operating system
}

func (journal *Journal) beginFile() error {
	// This kind of id begins with the time, so the names are in the right order.
	name := fmt.Sprintf("usage-%s.jsonl", uuid.NewV7())
	path := filepath.Join(journal.folder, name)
	file, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	journal.file, journal.size, journal.begun = file, 0, time.Now()
	journal.lock.Lock()
	defer journal.lock.Unlock()
	journal.writingTo = path
	return nil
}

func (journal *Journal) endFile() {
	if journal.file == nil {
		return
	}
	_ = journal.file.Close() // every line in it is on the disk already
	journal.file = nil
	journal.lock.Lock()
	defer journal.lock.Unlock()
	journal.writingTo = ""
}
