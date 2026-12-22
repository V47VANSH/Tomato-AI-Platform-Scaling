package mockprovider

import (
	"bytes"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// captureLog collects what the code under test writes to the log. t.Cleanup runs when the test ends.
func captureLog(t *testing.T) *bytes.Buffer {
	t.Helper()
	log := &bytes.Buffer{}
	before := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(log, nil)))
	t.Cleanup(func() { slog.SetDefault(before) })
	return log
}

// brokenLine is a caller whose connection fails after some successful writes.
type brokenLine struct {
	*httptest.ResponseRecorder
	writesThatWork int
}

func (line *brokenLine) Write(data []byte) (int, error) {
	if line.writesThatWork == 0 {
		return 0, errors.New("the line is dead")
	}
	line.writesThatWork--
	return line.ResponseRecorder.Write(data)
}

func TestGoodAnswersLeaveNoLogLine(t *testing.T) {
	log := captureLog(t)

	for _, body := range []string{plainRequest, streamedRequest, streamedRequestWithUsage} {
		send(NewServer(noDelays), "POST", chatAddress, body)
	}

	if log.Len() != 0 {
		t.Errorf("the log says %s", log)
	}
}

// A stream with usage is 12 events: 9 words, the reason it ended, the usage and [DONE]. The line may die at any of them.
func TestAStreamStopsAtTheFirstFailedWrite(t *testing.T) {
	for events := range 12 {
		t.Run(fmt.Sprintf("after %d events", events), func(t *testing.T) {
			log := captureLog(t)
			line := &brokenLine{ResponseRecorder: httptest.NewRecorder(), writesThatWork: events}

			NewServer(noDelays).ServeHTTP(line, httptest.NewRequest("POST", chatAddress, strings.NewReader(streamedRequestWithUsage)))

			if chunks, isComplete := readChunks(t, line.Body.String()); len(chunks) != events || isComplete {
				t.Errorf("got %d chunks, complete: %v", len(chunks), isComplete)
			}
			if strings.Count(log.String(), "the line is dead") != 1 {
				t.Errorf("expected one line in the log, got %q", log)
			}
		})
	}
}

func TestAFailedWriteOfAPlainAnswerIsLogged(t *testing.T) {
	for _, model := range []string{"mock-ok", "mock-error-500", "mock-breaks-midway"} {
		t.Run(model, func(t *testing.T) {
			log := captureLog(t)
			line := &brokenLine{ResponseRecorder: httptest.NewRecorder()}

			func() {
				defer func() { _ = recover() }() // mock-breaks-midway ends with its signal
				NewServer(noDelays).ServeHTTP(line, httptest.NewRequest("POST", chatAddress, strings.NewReader(requestFor(model, false))))
			}()

			if !strings.Contains(log.String(), "the line is dead") {
				t.Errorf("the log says %q", log)
			}
		})
	}
}

// brokenBody is a request whose body cannot be read to the end.
type brokenBody struct{}

func (brokenBody) Read([]byte) (int, error) { return 0, errors.New("the caller vanished") }

func TestABodyThatCannotBeReadIsRefused(t *testing.T) {
	recorder := httptest.NewRecorder()

	NewServer(noDelays).ServeHTTP(recorder, httptest.NewRequest("POST", chatAddress, brokenBody{}))

	if recorder.Code != http.StatusBadRequest {
		t.Errorf("status is %d, expected 400", recorder.Code)
	}
}
