package journal

import (
	"bufio"
	"context"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"log/slog"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"time"

	"tomato-ai-platform/gateway/internal/records"
)

const (
	handOverEvery = time.Minute

	// restingTime is how old the last line of a file must be. By then the ledger has these records from Redis. What it does
	// not have was lost there. It is also longer than any request, so a reservation that is still open belongs to a crash.
	restingTime = 5 * time.Minute
)

// Ledger is who finally keeps the usage. *LedgerClient is one.
type Ledger interface {
	// Add returns how many records were new. Without an error, the ledger has all of them.
	Add(ctx context.Context, usage []jsontext.Value) (added int, err error)
}

// HandOver compares our files with the ledger and deletes them, until ctx ends. Also files of earlier runs.
func (journal *Journal) HandOver(ctx context.Context, ledger Ledger) {
	next := time.NewTicker(handOverEvery)
	defer next.Stop()
	hasFailed := false
	for {
		select {
		case <-next.C:
			err := journal.handOverAll(ctx, ledger)
			if err != nil && !hasFailed && ctx.Err() == nil { // said once, and not every minute
				slog.Error("our journal cannot be compared with the ledger. Its files stay", "error", err)
			}
			hasFailed = err != nil
		case <-ctx.Done():
			return
		}
	}
}

func (journal *Journal) handOverAll(ctx context.Context, ledger Ledger) error {
	names, err := filepath.Glob(filepath.Join(journal.folder, "usage-*.jsonl")) // in the order of time
	if err != nil {
		return err
	}
	for position, name := range names {
		about, err := os.Stat(name)
		if err != nil {
			return err
		}
		if time.Since(about.ModTime()) < restingTime || name == journal.current() {
			return nil // the ones after it are younger
		}
		added, err := handOver(ctx, ledger, name, names[position+1:])
		if err != nil {
			return fmt.Errorf("%s: %w", filepath.Base(name), err)
		}
		if added > 0 {
			slog.Warn("the ledger did not have all usage. It does now", "records", added, "file", filepath.Base(name))
		}
		if err := os.Remove(name); err != nil {
			return err
		}
	}
	return nil
}

// handOver sends what was used by the requests of one file. later are the files after it, in which some of them ended.
func handOver(ctx context.Context, ledger Ledger, name string, later []string) (added int, err error) {
	open := map[string]jsontext.Value{} // reserved and not settled, by request: the estimate
	var waiting []jsontext.Value
	send := func(usage jsontext.Value) error {
		if usage != nil {
			waiting = append(waiting, usage)
		}
		if len(waiting) == 0 || usage != nil && len(waiting) < records.MostAtOnce {
			return nil
		}
		number, err := ledger.Add(ctx, waiting)
		added, waiting = added+number, nil
		return err
	}

	err = readFile(name, func(entry Entry) error {
		if entry.Event == Reserved {
			open[entry.Request] = entry.Usage
			return nil
		}
		delete(open, entry.Request)
		return send(entry.Usage) // nil if it cost nothing
	})
	if err != nil {
		return added, err
	}
	for _, name := range later {
		if len(open) == 0 {
			break
		}
		err := readFile(name, func(entry Entry) error {
			if entry.Event == Settled {
				delete(open, entry.Request)
			}
			return nil
		})
		if err != nil {
			return added, err
		}
	}
	for _, request := range slices.Sorted(maps.Keys(open)) { // we crashed while they were running
		if err := send(open[request]); err != nil {
			return added, err
		}
	}
	return added, send(nil) // the rest
}

// readFile gives each line to use, until that returns an error.
func readFile(name string, use func(Entry) error) error {
	file, err := os.Open(name)
	if err != nil {
		return err
	}
	defer file.Close()
	lines := bufio.NewScanner(file)
	for lines.Scan() {
		var entry Entry
		if json.Unmarshal(lines.Bytes(), &entry) != nil {
			// The computer stopped, or the disk failed, in the middle of this line. In the second case the next file has it whole.
			slog.Warn("a line of our journal is not whole", "file", filepath.Base(name))
			continue
		}
		if err := use(entry); err != nil {
			return err
		}
	}
	return lines.Err()
}

// current is the name of the file that is being written.
func (journal *Journal) current() string {
	journal.lock.Lock()
	defer journal.lock.Unlock()
	return journal.writingTo
}
