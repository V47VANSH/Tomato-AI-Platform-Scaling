// Package mockprovider_test runs the finished mock provider as a program of its own and calls it over the network.
//
// The rules inside it have unit tests beside the code. Here are the things that only exist from outside: starting,
// settings from the environment, real connections, and callers that leave.
package mockprovider_test

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

const (
	firstWordDelay = 100 * time.Millisecond
	wordDelay      = 50 * time.Millisecond
	wordsInAnswer  = 9
)

var (
	program string // where the compiled program is
	address string // where it listens
)

// TestMain runs once, before all tests of this folder. It compiles the program and starts it.
func TestMain(m *testing.M) {
	os.Exit(runWithProgram(m))
}

func runWithProgram(m *testing.M) int {
	folder, err := os.MkdirTemp("", "mockprovider")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(folder)

	program = filepath.Join(folder, "mockprovider")
	if runtime.GOOS == "windows" {
		program += ".exe"
	}
	build := exec.Command("go", "build", "-o", program, "tomato-ai-platform/gateway/cmd/mockprovider")
	if output, err := build.CombinedOutput(); err != nil {
		panic(fmt.Sprintf("the program does not compile: %v\n%s", err, output))
	}

	address = findFreeAddress()
	running := start(address, firstWordDelay.String())
	if err := running.Start(); err != nil {
		panic(err)
	}
	defer func() {
		_ = running.Process.Kill()
		_ = running.Wait()
	}()
	waitUntilHealthy()
	return m.Run()
}

// start prepares the program with these settings. The caller decides when it runs.
func start(address, firstWordDelay string) *exec.Cmd {
	command := exec.Command(program)
	command.Env = append(os.Environ(),
		"MOCK_PROVIDER_ADDRESS="+address,
		"MOCK_PROVIDER_FIRST_WORD_DELAY="+firstWordDelay,
		"MOCK_PROVIDER_WORD_DELAY="+wordDelay.String())
	return command
}

// findFreeAddress lets the system choose a port, by asking for port 0.
func findFreeAddress() string {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	defer listener.Close()
	return listener.Addr().String()
}

func waitUntilHealthy() {
	for range 100 {
		response, err := http.Get("http://" + address + "/health")
		if err == nil {
			response.Body.Close()
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	panic("the program does not answer")
}

func chat(ctx context.Context, model string, stream bool) (*http.Response, error) {
	body := fmt.Sprintf(`{"model": %q, "stream": %t, "messages": [{"role": "user", "content": "Hi"}]}`, model, stream)
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://"+address+"/v1/chat/completions", strings.NewReader(body))
	if err != nil {
		return nil, err
	}
	return http.DefaultClient.Do(request)
}

func TestWordsArriveOneByOneOverTheNetwork(t *testing.T) {
	begin := time.Now()
	response, err := chat(t.Context(), "mock-ok", true)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()

	var arrivals []time.Duration
	lines := bufio.NewScanner(response.Body)
	for lines.Scan() {
		if strings.Contains(lines.Text(), `"content":`) {
			arrivals = append(arrivals, time.Since(begin))
		}
	}

	if len(arrivals) != wordsInAnswer {
		t.Fatalf("got %d words, expected %d", len(arrivals), wordsInAnswer)
	}
	if arrivals[0] < firstWordDelay {
		t.Errorf("the first word came after %s, before its time", arrivals[0])
	}
	// If the words were collected and sent together, they would arrive at the same moment. The real time between the
	// first and the last is 400 ms; half of it leaves room for a busy computer.
	if spread := arrivals[wordsInAnswer-1] - arrivals[0]; spread < (wordsInAnswer-1)*wordDelay/2 {
		t.Errorf("all words arrived within %s", spread)
	}
}

func TestBreakingMidwayCutsTheConnection(t *testing.T) {
	for _, stream := range []bool{false, true} {
		t.Run(fmt.Sprintf("stream=%t", stream), func(t *testing.T) {
			response, err := chat(t.Context(), "mock-breaks-midway", stream)
			if err != nil {
				t.Fatalf("the answer did not start: %v", err)
			}
			defer response.Body.Close()
			received, err := io.ReadAll(response.Body)

			if response.StatusCode != http.StatusOK {
				t.Errorf("status is %d. The break must come after a good start", response.StatusCode)
			}
			if !errors.Is(err, io.ErrUnexpectedEOF) {
				t.Errorf("expected a cut connection, got %v", err)
			}
			if len(received) == 0 {
				t.Error("nothing arrived before the break")
			}
		})
	}
}

func TestSilenceLastsUntilTheCallerGivesUp(t *testing.T) {
	ctx, stop := context.WithTimeout(t.Context(), 300*time.Millisecond)
	defer stop()

	response, err := chat(ctx, "mock-timeout", false)

	if err == nil {
		response.Body.Close()
	}
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Errorf("expected the caller's own time limit, got %v", err)
	}
}

// One caller's failure must not disturb the others: every kind of answer at the same time.
func TestManyCallersAtOnceEachGetTheirOwnAnswer(t *testing.T) {
	expected := map[string]int{"mock-ok": 200, "mock-error-429": 429, "mock-error-500": 500, "no-such-model": 404}

	var callers sync.WaitGroup
	for range 25 {
		for model, status := range expected {
			callers.Go(func() {
				response, err := chat(t.Context(), model, false)
				if err != nil {
					t.Errorf("%s: %v", model, err)
					return
				}
				defer response.Body.Close()
				if response.StatusCode != status {
					t.Errorf("%s: status is %d, expected %d", model, response.StatusCode, status)
				}
			})
		}
	}
	callers.Wait()
}

func TestItDoesNotStart(t *testing.T) {
	cases := []struct {
		name           string
		address        string
		firstWordDelay string
		reason         string
	}{
		{"with a wrong setting", "127.0.0.1:0", "soon", "MOCK_PROVIDER_FIRST_WORD_DELAY"},
		{"on a port that is taken", address, "0s", address},
	}

	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			command := start(testCase.address, testCase.firstWordDelay)
			output := &bytes.Buffer{}
			command.Stdout = output

			err := command.Run()

			var exit *exec.ExitError
			if !errors.As(err, &exit) || exit.ExitCode() != 1 {
				t.Errorf("expected exit code 1, got %v", err)
			}
			if !strings.Contains(output.String(), testCase.reason) {
				t.Errorf("the log does not name the reason: %s", output)
			}
		})
	}
}
