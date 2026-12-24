package journal

import (
	"bytes"
	"encoding/json/jsontext"
	"encoding/json/v2"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"
)

func open(t *testing.T, folder string) *Journal {
	t.Helper()
	journal, err := Open(folder)
	if err != nil {
		t.Fatal(err)
	}
	return journal
}

func settled(number int) Entry {
	return Entry{Event: Settled, Request: fmt.Sprint(number), Usage: jsontext.Value(`{"cost_micro_inr":5}`)}
}

// read returns the lines of each file, the oldest file first.
func read(t *testing.T, folder string) [][]string {
	t.Helper()
	names, err := filepath.Glob(filepath.Join(folder, "usage-*.jsonl")) // in the order of the alphabet
	if err != nil {
		t.Fatal(err)
	}
	var files [][]string
	for _, name := range names {
		text, err := os.ReadFile(name)
		if err != nil {
			t.Fatal(err)
		}
		var lines []string
		for line := range strings.Lines(string(text)) {
			lines = append(lines, strings.TrimSuffix(line, "\n"))
		}
		files = append(files, lines)
	}
	return files
}

// readLog collects what is logged during a test. The function returns the messages without their time.
func readLog(t *testing.T) func() string {
	t.Helper()
	var text bytes.Buffer
	before := slog.Default()
	t.Cleanup(func() { slog.SetDefault(before) })
	withoutTime := func(_ []string, attribute slog.Attr) slog.Attr {
		if attribute.Key == slog.TimeKey || attribute.Key == "error" {
			return slog.Attr{}
		}
		return attribute
	}
	slog.SetDefault(slog.New(slog.NewTextHandler(&text, &slog.HandlerOptions{ReplaceAttr: withoutTime})))
	return text.String
}

func TestWhatALineSays(t *testing.T) {
	folder := filepath.Join(t.TempDir(), "not", "there yet")
	journal := open(t, folder)
	journal.Add(Entry{Event: Reserved, Request: "r1", Usage: jsontext.Value(`{"cost_micro_inr":9}`)})
	journal.Add(Entry{Event: Settled, Request: "r1", Usage: jsontext.Value(`{"cost_micro_inr":5}`)})
	journal.Add(Entry{Event: Settled, Request: "r2"})
	journal.Add(Entry{Event: Settled, Request: "broken", Usage: jsontext.Value(`{"cost`)})
	journal.Close()

	expected := []string{
		`{"event":"reserved","request_id":"r1","usage":{"cost_micro_inr":9}}`,
		`{"event":"settled","request_id":"r1","usage":{"cost_micro_inr":5}}`,
		`{"event":"settled","request_id":"r2"}`,
	}
	if files := read(t, folder); len(files) != 1 || strings.Join(files[0], "\n") != strings.Join(expected, "\n") {
		t.Errorf("got %q", files)
	}
}

func TestLinesReachTheDiskWithoutClosing(t *testing.T) {
	synctest.Test(t, func(t *testing.T) { // in here, time is pretended and passes at once
		folder := t.TempDir()
		journal := open(t, folder)
		defer journal.Close()
		journal.Add(settled(1))
		if files := read(t, folder); len(files[0]) != 0 {
			t.Error("the caller waited for the disk")
		}
		time.Sleep(writeEvery)
		synctest.Wait()
		if files := read(t, folder); len(files[0]) != 1 {
			t.Errorf("after %s: %q", writeEvery, files)
		}
	})
}

func TestManyRequestsWriteAtOnce(t *testing.T) {
	folder := t.TempDir()
	journal := open(t, folder)
	var all sync.WaitGroup
	for number := range 2000 {
		all.Go(func() { journal.Add(settled(number)) })
	}
	all.Wait()
	journal.Close()

	seen := map[string]int{}
	for _, line := range read(t, folder)[0] {
		var entry Entry
		if err := json.Unmarshal([]byte(line), &entry); err != nil {
			t.Fatalf("%q: %v", line, err)
		}
		seen[entry.Request]++
	}
	if len(seen) != 2000 {
		t.Errorf("%d of 2000 requests were written", len(seen))
	}
}

func TestANewFileAfterFiveMinutes(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		folder := t.TempDir()
		journal := open(t, folder)
		journal.Add(settled(1))
		time.Sleep(longestFile - 2*writeEvery)
		journal.Add(settled(2))
		time.Sleep(writeEvery) // the last lines of the first file
		synctest.Wait()
		if files := read(t, folder); len(files) != 1 {
			t.Errorf("%d files after less than %s", len(files), longestFile)
		}
		journal.Add(settled(3)) // is written when the file is exactly five minutes old
		time.Sleep(writeEvery)
		synctest.Wait()
		if files := read(t, folder); len(files) != 2 {
			t.Errorf("%d files after %s", len(files), longestFile)
		}
		time.Sleep(time.Hour) // nothing to write: no empty files
		journal.Add(settled(4))
		journal.Close()
		if files := read(t, folder); len(files) != 3 || len(files[0]) != 2 || len(files[1]) != 1 || len(files[2]) != 1 {
			t.Errorf("got %q", files)
		}
	})
}

func TestAQuietGatewayKeepsItsEmptyFile(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		journal := open(t, t.TempDir())
		first := journal.current()
		time.Sleep(3 * longestFile)
		synctest.Wait()
		if now := journal.current(); now != first {
			t.Errorf("%q was ended without a line in it", first)
		}
		journal.Close()
	})
}

func TestANewFileWhenOneIsFull(t *testing.T) {
	folder := t.TempDir()
	journal := open(t, folder)
	journal.Close()
	journal.file, journal.size, journal.begun = nil, 0, time.Now()

	for _, step := range []struct{ size, files, sizeAfter int }{
		{0, 2, 3}, // the first file is from Open
		{largestFile - 1, 2, largestFile + 2},
		{largestFile, 3, 3},
	} {
		journal.size = step.size
		journal.waiting = []byte("12\n")
		journal.writeWaiting()
		if files := read(t, folder); len(files) != step.files || journal.size != step.sizeAfter {
			t.Errorf("%+v: got %d files and %d bytes", step, len(files), journal.size)
		}
	}
	journal.endFile()
}

func TestFilesOfEarlierRunsStay(t *testing.T) {
	folder := t.TempDir()
	for number := range 2 {
		journal := open(t, folder)
		journal.Add(settled(number))
		journal.Close()
	}
	if files := read(t, folder); len(files) != 2 || len(files[0]) != 1 || !strings.Contains(files[0][0], `"0"`) {
		t.Errorf("got %q", files)
	}
}

// A disk that fails is played by a file that is closed already, and by a folder that is gone.
func TestWhatTheDiskRefusedIsWrittenLater(t *testing.T) {
	log := readLog(t)
	synctest.Test(t, func(t *testing.T) {
		folder := filepath.Join(t.TempDir(), "disk")
		journal := open(t, folder)
		defer journal.Close()
		journal.file.Close()
		if err := os.RemoveAll(folder); err != nil {
			t.Fatal(err)
		}
		journal.Add(settled(1))
		time.Sleep(time.Second)
		journal.Add(settled(2))
		time.Sleep(time.Second)
		synctest.Wait()

		if err := os.Mkdir(folder, 0o700); err != nil {
			t.Fatal(err)
		}
		time.Sleep(writeEvery)
		synctest.Wait()
		if files := read(t, folder); len(files) != 1 || len(files[0]) != 2 {
			t.Errorf("got %q", files)
		}
	})
	expected := "level=ERROR msg=\"usage cannot be written to our disk\"\nlevel=INFO msg=\"usage is written to our disk again\"\n"
	if log() != expected {
		t.Errorf("the log says %s", log())
	}
}

func TestABrokenDiskCannotFillTheMemory(t *testing.T) {
	log := readLog(t)
	journal := open(t, t.TempDir())
	journal.Close() // nobody writes any more, so the lines wait

	line, err := settled(1).line()
	if err != nil {
		t.Fatal(err)
	}
	journal.waiting = bytes.Repeat([]byte("x"), mostWaiting-len(line))
	journal.Add(settled(1)) // exactly fits
	journal.Add(settled(2))
	journal.Add(settled(3))
	if len(journal.waiting) != mostWaiting || journal.lost != 2 {
		t.Errorf("%d bytes wait and %d entries are lost", len(journal.waiting), journal.lost)
	}

	journal.writeWaiting() // the disk works again
	defer journal.endFile()
	if len(journal.waiting) != 0 || cap(journal.waiting) != 0 || journal.lost != 0 {
		t.Errorf("%d bytes still wait in %d, %d entries lost", len(journal.waiting), cap(journal.waiting), journal.lost)
	}
	if expected := "level=ERROR msg=\"usage was lost, because our disk failed for too long\" entries=2\n"; log() != expected {
		t.Errorf("the log says %s", log())
	}
}

func TestAFolderThatCannotBeUsed(t *testing.T) {
	file := filepath.Join(t.TempDir(), "file")
	if err := os.WriteFile(file, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Open(file); err == nil {
		t.Error("a file was taken for a folder")
	}
}
