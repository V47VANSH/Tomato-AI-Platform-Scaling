package journal

import (
	"context"
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"tomato-ai-platform/gateway/internal/records"
)

// pretendLedger keeps the deliveries, and can fail.
type pretendLedger struct {
	deliveries []string
	fails      error
	afterwards int // it fails only after this many deliveries
	missed     int // how many of each delivery were new
}

func (ledger *pretendLedger) Add(_ context.Context, usage []jsontext.Value) (int, error) {
	if ledger.fails != nil && len(ledger.deliveries) >= ledger.afterwards {
		return 0, ledger.fails
	}
	var all []string
	for _, one := range usage {
		all = append(all, string(one))
	}
	ledger.deliveries = append(ledger.deliveries, strings.Join(all, " "))
	return ledger.missed, nil
}

// putFile writes a file as if its last line was this old.
func putFile(t *testing.T, folder, name string, age time.Duration, lines ...string) string {
	t.Helper()
	path := filepath.Join(folder, "usage-"+name+".jsonl")
	if err := os.WriteFile(path, []byte(strings.Join(lines, "\n")), 0o600); err != nil {
		t.Fatal(err)
	}
	last := time.Now().Add(-age)
	if err := os.Chtimes(path, last, last); err != nil {
		t.Fatal(err)
	}
	return path
}

func reserved(request, usage string) string {
	return fmt.Sprintf(`{"event":"reserved","request_id":%q,"usage":%s}`, request, usage)
}

func paid(request, usage string) string {
	return fmt.Sprintf(`{"event":"settled","request_id":%q,"usage":%s}`, request, usage)
}

func exists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func TestWhatTheLedgerGetsFromAFile(t *testing.T) {
	const old = time.Hour
	for _, testCase := range []struct {
		name     string
		first    []string
		later    []string
		expected string
	}{
		{"a request that ended", []string{reserved("a", "1"), paid("a", "2")}, nil, "2"},
		{"two at once", []string{reserved("a", "1"), reserved("b", "3"), paid("b", "4"), paid("a", "2")}, nil, "4 2"},
		{"one that cost nothing", []string{reserved("a", "1"), `{"event":"settled","request_id":"a"}`}, nil, ""},
		{"a crash", []string{reserved("b", "3"), reserved("a", "1")}, nil, "1 3"},
		{"one that ended in the next file", []string{reserved("a", "1"), reserved("b", "3")}, []string{paid("a", "2")}, "3"},
		{"the same id reserved later is no end", []string{reserved("a", "1")}, []string{reserved("a", "1")}, "1"},
		{"a line that was cut off", []string{paid("a", "2"), `{"event":"settl`}, nil, "2"},
		{"no line at all", nil, nil, ""},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			readLog(t)
			folder := t.TempDir()
			first := putFile(t, folder, "1", old, testCase.first...)
			later := []string{putFile(t, folder, "2", old, testCase.later...)}
			ledger := &pretendLedger{}
			if _, err := handOver(t.Context(), ledger, first, later); err != nil {
				t.Fatal(err)
			}
			if got := strings.Join(ledger.deliveries, "|"); got != testCase.expected {
				t.Errorf("got %q, expected %q", got, testCase.expected)
			}
		})
	}
}

func TestManyRecordsComeInSeveralDeliveries(t *testing.T) {
	for number, expected := range map[int]string{
		records.MostAtOnce: "500", records.MostAtOnce + 1: "500 1", 2 * records.MostAtOnce: "500 500",
	} {
		var lines []string
		for request := range number {
			lines = append(lines, paid(fmt.Sprint(request), "7"))
		}
		ledger := &pretendLedger{missed: 3}
		added, err := handOver(t.Context(), ledger, putFile(t, t.TempDir(), "1", 0, lines...), nil)
		if err != nil {
			t.Fatal(err)
		}
		var sizes []string
		for _, delivery := range ledger.deliveries {
			sizes = append(sizes, fmt.Sprint(strings.Count(delivery, "7")))
		}
		if got := strings.Join(sizes, " "); got != expected || added != 3*len(ledger.deliveries) {
			t.Errorf("%d records: deliveries of %s, %d new", number, got, added)
		}
	}
}

func TestOnlyRestingFilesAreHandedOver(t *testing.T) {
	log := readLog(t)
	folder := t.TempDir()
	old := putFile(t, folder, "0-old", 5*time.Minute+time.Second, paid("a", "1"))
	young := putFile(t, folder, "0-young", 4*time.Minute, paid("b", "2"))
	journal := open(t, folder)
	defer journal.Close()
	ledger := &pretendLedger{missed: 1}
	if err := journal.handOverAll(t.Context(), ledger); err != nil {
		t.Fatal(err)
	}
	if exists(old) || !exists(young) || strings.Join(ledger.deliveries, "|") != "1" {
		t.Errorf("handed over: %q", ledger.deliveries)
	}
	if !strings.Contains(log(), "records=1 file=usage-0-old.jsonl") {
		t.Errorf("the log says %s", log())
	}
}

func TestTheFileThatIsWrittenStays(t *testing.T) {
	journal := open(t, t.TempDir())
	defer journal.Close()
	long := time.Now().Add(-24 * time.Hour)
	if err := os.Chtimes(journal.current(), long, long); err != nil { // nobody has asked us for a day
		t.Fatal(err)
	}
	if err := journal.handOverAll(t.Context(), &pretendLedger{}); err != nil {
		t.Fatal(err)
	}
	if !exists(journal.current()) {
		t.Error("it is gone")
	}
}

// A file is only deleted when the ledger has everything. What it gets twice does no harm.
func TestAFileStaysUntilTheLedgerHasIt(t *testing.T) {
	log := readLog(t)
	folder := t.TempDir()
	var lines []string
	for request := range records.MostAtOnce + 1 {
		lines = append(lines, paid(fmt.Sprint(request), "7"))
	}
	first := putFile(t, folder, "0-first", time.Hour, lines...)
	second := putFile(t, folder, "0-second", time.Hour, paid("b", "2"))
	journal := open(t, folder)
	defer journal.Close()
	ledger := &pretendLedger{fails: errors.New("away"), afterwards: 1}
	if err := journal.handOverAll(t.Context(), ledger); !errors.Is(err, ledger.fails) || !strings.Contains(err.Error(), "0-first") {
		t.Errorf("got %v", err)
	}
	if !exists(first) || !exists(second) {
		t.Error("a file is gone")
	}
	ledger.fails = nil
	if err := journal.handOverAll(t.Context(), ledger); err != nil {
		t.Fatal(err)
	}
	if exists(first) || exists(second) || len(ledger.deliveries) != 4 {
		t.Errorf("%d deliveries", len(ledger.deliveries))
	}
	if log() != "" { // nothing was new
		t.Errorf("the log says %s", log())
	}
}

func TestFilesAreHandedOverEveryMinute(t *testing.T) {
	synctest.Test(t, func(t *testing.T) { // in here, time is pretended and passes at once
		log := readLog(t)
		folder := t.TempDir()
		journal := open(t, folder)
		file := putFile(t, folder, "0-old", time.Hour, paid("a", "1"))
		ledger := &pretendLedger{fails: errors.New("away")}
		ctx, stop := context.WithCancel(t.Context())
		stopped := make(chan struct{})
		go func() {
			journal.HandOver(ctx, ledger)
			close(stopped)
		}()
		time.Sleep(3*handOverEvery + time.Second)
		synctest.Wait() // until it sleeps again, or we would read the log while it writes there
		if !exists(file) || strings.Count(log(), "cannot be compared") != 1 {
			t.Errorf("the log says %s", log())
		}
		stop()
		<-stopped
		ledger.fails = nil
		ctx, stop = context.WithCancel(t.Context())
		go journal.HandOver(ctx, ledger)
		time.Sleep(handOverEvery + time.Second)
		if exists(file) {
			t.Error("the file is still there")
		}
		stop()
		journal.Close()
	})
}

func TestTheClientOfTheLedger(t *testing.T) {
	var got string
	answer, status := `{"new": 1}`, http.StatusOK
	ingester := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		body := make([]byte, 100)
		length, _ := request.Body.Read(body)
		got = request.Method + " " + request.URL.Path + " " + request.Header.Get("Authorization") + " " + string(body[:length])
		response.WriteHeader(status)
		fmt.Fprint(response, answer)
	}))
	ledger := NewLedgerClient(ingester.URL, "secret")
	if ledger.client.Timeout < 10*time.Second { // 0 would mean for ever, and nothing would be handed over any more
		t.Errorf("it waits for %s", ledger.client.Timeout)
	}
	usage := []jsontext.Value{jsontext.Value(`{"a":1}`), jsontext.Value(`{"b":2}`)}
	if added, err := ledger.Add(t.Context(), usage); err != nil || added != 1 {
		t.Errorf("got %d and %v", added, err)
	}
	if expected := `POST /internal/usage Bearer secret [{"a":1},{"b":2}]`; got != expected {
		t.Errorf("sent %s", got)
	}

	status = http.StatusServiceUnavailable
	if _, err := ledger.Add(t.Context(), usage); err == nil || !strings.Contains(err.Error(), "503") {
		t.Errorf("a refusal: %v", err)
	}
	status, answer = http.StatusOK, "<html>"
	if _, err := ledger.Add(t.Context(), usage); err == nil {
		t.Error("an answer of somebody else was accepted")
	}
	ingester.Close()
	if _, err := ledger.Add(t.Context(), usage); err == nil {
		t.Error("nobody was there, and it was accepted")
	}
}

// A gateway hands over a file every five minutes, for months. In the load test its memory rose at the first of them, and
// ten minutes are too short to see whether it comes back.
func TestHandingOverLeavesNothingInMemory(t *testing.T) {
	const (
		requests   = 2000 // in each file
		rounds     = 20
		mostGrowth = 64 << 10 // less than two bytes for each request
	)
	ingester := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		_, _ = io.Copy(io.Discard, request.Body)
		_, _ = io.WriteString(response, `{"new":1}`)
	}))
	defer ingester.Close()
	var lines []string
	for request := range requests {
		id := fmt.Sprint("request ", request)
		lines = append(lines, reserved(id, `{"cost":1}`), paid(id, `{"cost":2}`))
	}
	file, ledger := putFile(t, t.TempDir(), "1", 0, lines...), NewLedgerClient(ingester.URL, "token")

	memoryAfter := func(times int) (bytes uint64) {
		for range times {
			if added, err := handOver(t.Context(), ledger, file, nil); err != nil || added != requests/records.MostAtOnce {
				t.Fatalf("%d new, %v", added, err)
			}
		}
		runtime.GC()
		runtime.GC() // the second one also empties what Go keeps ready for the next use
		var memory runtime.MemStats
		runtime.ReadMemStats(&memory)
		return memory.HeapAlloc
	}
	first := memoryAfter(3)
	if last := memoryAfter(rounds); last > first+mostGrowth {
		t.Errorf("%d KB became %d KB", first>>10, last>>10)
	}
}
