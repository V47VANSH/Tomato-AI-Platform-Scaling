package gateway_test

import (
	"bufio"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/config"
	"tomato-ai-platform/gateway/internal/journal"
	"tomato-ai-platform/gateway/internal/records"
)

const usageStream = "tomato:stream:usage"

// send sends a body as it is, and returns the status and the whole answer.
func (platform *platform) send(body string) (int, string) {
	platform.t.Helper()
	request, err := http.NewRequestWithContext(platform.t.Context(), http.MethodPost, "http://"+platform.address+"/v1/chat/completions", strings.NewReader(body))
	if err != nil {
		platform.t.Fatal(err)
	}
	request.Header.Set("Authorization", "Bearer "+newKey("first"))
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	answer, err := io.ReadAll(response.Body)
	if err != nil {
		platform.t.Fatal(err)
	}
	return response.StatusCode, string(answer)
}

// usage returns the records that wait for the ledger, by request.
func (platform *platform) usage() map[string]records.Usage {
	platform.t.Helper()
	found := map[string]records.Usage{}
	entries, _ := platform.redis.Stream(usageStream) // an error means that there is none yet
	for _, entry := range entries {
		var record records.Usage
		if err := json.Unmarshal([]byte(entry.Values[1]), &record); err != nil {
			platform.t.Fatal(err)
		}
		if _, isDouble := found[record.RequestID]; isDouble {
			platform.t.Errorf("request %s is paid twice", record.RequestID)
		}
		found[record.RequestID] = record
	}
	return found
}

// readJournal returns how often each event is in the journals of all gateways.
func (platform *platform) readJournal() map[journal.Event]int {
	platform.t.Helper()
	files, err := filepath.Glob(filepath.Join(platform.settings.StateFolder, "journal", "*"))
	if err != nil || len(files) == 0 {
		platform.t.Fatalf("no journal: %v", err)
	}
	events := map[journal.Event]int{}
	for _, name := range files {
		file, err := os.Open(name)
		if err != nil {
			platform.t.Fatal(err)
		}
		for lines := bufio.NewScanner(file); lines.Scan(); {
			var entry struct {
				Event journal.Event `json:"event"`
			}
			if err := json.Unmarshal(lines.Bytes(), &entry); err != nil {
				platform.t.Fatal(err)
			}
			events[entry.Event]++
		}
		file.Close()
	}
	return events
}

// What a judge looks for: the personal data of a customer in what a provider received.
func TestNothingPersonalLeavesTheHouse(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	personal := []string{"98765 43210", "asha@example.com", "ABCPE1234F", "2341 2341 2346"}
	text := "I am at " + strings.Join(personal, " and ")
	for _, stream := range []string{"false", "true"} {
		if status, answer := platform.send(`{"model": "auto", "stream": ` + stream + `, "messages": [{"role": "user", "content": "` + text + `"}]}`); status != http.StatusOK {
			t.Fatalf("got %d %s", status, answer)
		}
	}
	response, err := http.Get(platform.mock.URL + "/mock/requests")
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	received, _ := io.ReadAll(response.Body)
	if count := strings.Count(string(received), "[PHONE_1]"); count != 2 {
		t.Errorf("the provider received the token %d times: %s", count, received)
	}
	for _, value := range personal {
		if strings.Contains(string(received), value) {
			t.Errorf("the provider received %s", value)
		}
	}
}

func TestTwoGatewaysShareOneLimit(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok")
	perMinute := 5
	platform.document.Keys[0].RPMLimit = &perMinute
	first := platform.startGateway()
	platform.waitUntilReady()
	second := platform.startGateway()
	platform.waitUntilReady()

	accepted := 0
	for number := range 10 {
		platform.gateway = []*gateway{first, second}[number%2]
		if platform.status(newKey("first")) == http.StatusOK {
			accepted++
		}
	}
	if accepted != perMinute {
		t.Errorf("%d of 10 requests were accepted, and the limit is %d", accepted, perMinute)
	}
}

func TestABudgetStopsATeamOnAllGateways(t *testing.T) {
	platform := newPlatform(t, manyPlaces, "a/mock-ok")
	tokens := int64(1) // the first request is always answered, and uses more
	platform.document.Teams[0].Budgets = []config.BudgetDocument{{Period: "month", Tokens: &tokens}}
	platform.startGateway()
	platform.waitUntilReady()
	if got := platform.status(newKey("first")); got != http.StatusOK {
		t.Fatalf("the first request: %d", got)
	}
	platform.startGateway()
	platform.waitUntilReady()
	status, answer := platform.send(`{"model": "auto", "messages": [{"role": "user", "content": "hi"}]}`)
	if status != http.StatusTooManyRequests || !strings.Contains(answer, "budget_exceeded") {
		t.Errorf("got %d %s", status, answer)
	}
}

// The most important promise of the billing: whatever happens to Redis, every answer is paid once.
func TestRedisGoesAwayAndNoRecordIsLost(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	answered := 0
	ask := func(times int) {
		t.Helper()
		for range times {
			if got := platform.status(newKey("first")); got != http.StatusOK {
				t.Fatalf("answer %d: %d", answered, got)
			}
			answered++
		}
	}
	ask(3)
	open, err := platform.ask(t.Context(), newKey("first"), "auto", true) // begins before the outage and ends in it
	if err != nil {
		t.Fatal(err)
	}
	platform.redis.SetError("LOADING Redis is loading the dataset in memory")
	if seen := readStream(open, time.Now()); !seen.isWhole {
		t.Error("the open answer broke off")
	}
	answered++
	ask(5)
	platform.redis.SetError("")
	ask(2)

	eventually(t, "all usage is in Redis", func() bool { return len(platform.usage()) == answered })
	for request, record := range platform.usage() {
		if record.InputTokens == 0 || record.OutputTokens == 0 || record.IsEstimated {
			t.Errorf("request %s: %+v", request, record)
		}
	}
	platform.stopGateway()
	<-platform.stopped
	if events := platform.readJournal(); events[journal.Reserved] != answered || events[journal.Settled] != answered {
		t.Errorf("%d answers, and the journal has %v", answered, events)
	}
}

func TestACallerWhoLeavesPaysForWhatTheySaw(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	platform.askAndLeave(t)
	eventually(t, "it is paid", func() bool { return len(platform.usage()) == 1 })
	for _, record := range platform.usage() {
		if !record.IsEstimated || record.InputTokens == 0 {
			t.Errorf("got %+v", record)
		}
	}
}
