package mockprovider

import (
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"
)

// receivedRequest is one chat request, as it arrived.
type receivedRequest struct {
	ReceivedAt time.Time         `json:"received_at"`
	Headers    map[string]string `json:"headers"`

	// Body is the exact text and not JSON that we read and wrote again. A search in it is then a search in what was
	// really sent.
	Body string `json:"body"`
}

// requestLog remembers requests. Many requests arrive at the same time, each in its own goroutine, which is a very
// light thread. The lock lets only one of them touch the list at a time.
//
// An empty requestLog is ready to use, so it needs no function that creates it.
type requestLog struct {
	lock     sync.Mutex
	requests []receivedRequest
}

func (log *requestLog) add(headers http.Header, body []byte, receivedAt time.Time) {
	log.lock.Lock()
	defer log.lock.Unlock() // runs when this function ends, like leaving a "with lock:" block

	log.requests = append(log.requests, receivedRequest{
		ReceivedAt: receivedAt,
		Headers:    copyWithoutKey(headers),
		Body:       string(body),
	})
}

// list returns a copy, because the caller reads it after the lock is open again.
func (log *requestLog) list() []receivedRequest {
	log.lock.Lock()
	defer log.lock.Unlock()

	return slices.Clone(log.requests)
}

func (log *requestLog) clear() {
	log.lock.Lock()
	defer log.lock.Unlock()

	log.requests = nil
}

// copyWithoutKey copies the headers but hides the caller's API key, which must never be written anywhere.
func copyWithoutKey(headers http.Header) map[string]string {
	copied := make(map[string]string)
	for name, values := range headers { // one name can come with several values
		copied[name] = strings.Join(values, ", ")
	}
	for _, name := range []string{"Authorization", "X-Api-Key"} {
		if _, hasKey := copied[name]; hasKey {
			copied[name] = "[hidden]"
		}
	}
	return copied
}

func (provider *mockProvider) showRequests(response http.ResponseWriter, _ *http.Request) {
	requests := provider.received.list()
	if requests == nil {
		requests = []receivedRequest{} // becomes [] in JSON, where nil would become null
	}
	sendJSON(response, http.StatusOK, map[string][]receivedRequest{"requests": requests})
}

func (provider *mockProvider) clearRequests(response http.ResponseWriter, _ *http.Request) {
	provider.received.clear()
	response.WriteHeader(http.StatusNoContent)
}
