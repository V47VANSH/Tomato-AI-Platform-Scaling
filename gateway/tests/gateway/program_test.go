package gateway_test

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// The finished program must say why it does not start.
func TestTheProgramDoesNotStart(t *testing.T) {
	program := filepath.Join(t.TempDir(), "gateway")
	if runtime.GOOS == "windows" {
		program += ".exe"
	}
	if output, err := exec.Command("go", "build", "-o", program, "tomato-ai-platform/gateway/cmd/gateway").CombinedOutput(); err != nil {
		t.Fatalf("the program does not compile: %v\n%s", err, output)
	}
	taken := startPlatform(t, manyPlaces, "a/mock-ok").address

	for name, testCase := range map[string]struct{ setting, reason string }{
		"without a token":         {"TOMATO_GATEWAY_TOKEN=", "TOMATO_GATEWAY_TOKEN is not set"},
		"with a wrong key":        {"TOMATO_ENCRYPTION_KEY=short", "TOMATO_ENCRYPTION_KEY: the encryption key must be"},
		"without redis's address": {"REDIS_LIMITS_URL=somewhere:secret", "REDIS_LIMITS_URL is not an address"},
		"without the other one":   {"REDIS_QUEUE_URL=somewhere:secret", "REDIS_QUEUE_URL is not an address"},
		"on a port that is taken": {"GATEWAY_ADDRESS=" + taken, taken},
	} {
		t.Run(name, func(t *testing.T) {
			command := exec.Command(program)
			command.Env = append(os.Environ(), "TOMATO_GATEWAY_TOKEN=a", "TOMATO_JOURNAL_TOKEN=b", "TOMATO_ENCRYPTION_KEY="+encryptionKey,
				"TOMATO_STATE_DIR="+t.TempDir(), testCase.setting)
			output, err := command.Output()
			if exit, ok := errors.AsType[*exec.ExitError](err); !ok || exit.ExitCode() != 1 {
				t.Errorf("expected exit code 1, got %v", err)
			}
			if !strings.Contains(string(output), testCase.reason) {
				t.Errorf("the log does not name the reason: %s", output)
			}
			if strings.Contains(string(output), "secret") {
				t.Errorf("the log repeats a value that can hold a password: %s", output)
			}
		})
	}
}
