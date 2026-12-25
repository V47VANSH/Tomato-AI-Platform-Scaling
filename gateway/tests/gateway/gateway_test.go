package gateway_test

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/config"
)

func TestWordsArriveOneByOneThroughTheGateway(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	begin := time.Now()
	response, err := platform.ask(t.Context(), newKey("first"), "auto", true)
	if err != nil {
		t.Fatal(err)
	}
	seen := readStream(response, begin)

	if seen.text != mockAnswer || !seen.isWhole {
		t.Fatalf("got %+v", seen)
	}
	last := len(seen.arrivals) - 1
	if seen.arrivals[0] < firstWord {
		t.Errorf("the first word came after %s", seen.arrivals[0])
	}
	if spread := seen.arrivals[last] - seen.arrivals[0]; spread < time.Duration(last)*wordPause/2 {
		t.Errorf("all words came within %s, so somebody collected them", spread)
	}
}

func TestEveryWayAProviderCanFail(t *testing.T) {
	for _, broken := range []string{"mock-error-429", "mock-error-500", "no-such-model"} {
		platform := startPlatform(t, manyPlaces, "a/"+broken, "b/mock-ok")
		for _, stream := range []bool{false, true} {
			response, err := platform.ask(t.Context(), newKey("first"), "auto", stream)
			if err != nil {
				t.Fatal(err)
			}
			body, _ := io.ReadAll(response.Body)
			response.Body.Close()
			if response.StatusCode != http.StatusOK || response.Header.Get("X-Tomato-Provider") != "b" {
				t.Errorf("%s, stream=%t: %d by %q: %s", broken, stream, response.StatusCode, response.Header.Get("X-Tomato-Provider"), body)
			}
		}
	}
}

func TestABreakInTheMiddle(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-breaks-midway", "b/mock-ok")

	whole, err := platform.ask(t.Context(), newKey("first"), "auto", false)
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(whole.Body)
	whole.Body.Close()
	if whole.StatusCode != http.StatusOK || !strings.Contains(string(body), mockAnswer) || whole.Header.Get("X-Tomato-Provider") != "b" {
		t.Errorf("whole: %d %s", whole.StatusCode, body)
	}

	response, err := platform.ask(t.Context(), newKey("first"), "auto", true)
	if err != nil {
		t.Fatal(err)
	}
	if seen := readStream(response, time.Now()); seen.isWhole || !seen.hasError || seen.text == "" {
		t.Errorf("streamed: %+v", seen)
	}
}

func TestACustomModelOnThisComputer(t *testing.T) {
	for _, isAllowed := range []bool{false, true} {
		platform := newPlatform(t, manyPlaces, "custom/mock-ok", "usual/mock-ok")
		platform.document.Providers[0].IsCustom = true
		platform.settings.AllowsPrivateURLs = isAllowed
		platform.startGateway()
		platform.waitUntilReady()

		expected := map[bool]string{false: "usual", true: "custom"}[isAllowed]
		response, err := platform.ask(t.Context(), newKey("first"), "auto", false)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != http.StatusOK || response.Header.Get("X-Tomato-Provider") != expected || platform.mockCalls.Load() != 1 {
			t.Errorf("allowed: %t. Got %d by %q after %d calls", isAllowed, response.StatusCode, response.Header.Get("X-Tomato-Provider"), platform.mockCalls.Load())
		}
	}
}

func TestAllProvidersFail(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok", "a/mock-error-500")
	response, err := platform.ask(t.Context(), newKey("first"), "auto", false, "X-Tomato-Chaos", "fail-provider=a")
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	body, _ := io.ReadAll(response.Body)
	if response.StatusCode != http.StatusServiceUnavailable || !strings.Contains(string(body), "all_providers_failed") || response.Header.Get("Retry-After") == "" {
		t.Errorf("got %d %s with %v", response.StatusCode, body, response.Header)
	}
}

// The evaluators create a team and use its key at once.
func TestANewKeyWorksAtOnce(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	status := func(key string) int {
		response, err := platform.ask(t.Context(), key, "auto", false)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		return response.StatusCode
	}
	if got := status(newKey("second")); got != http.StatusUnauthorized {
		t.Errorf("before it was made: %d", got)
	}
	platform.change(func(document *config.Document) {
		document.Keys = append(document.Keys, describeKey(newKey("second")))
	})
	var callers sync.WaitGroup
	for range 50 {
		callers.Go(func() {
			if got := status(newKey("second")); got != http.StatusOK {
				t.Errorf("after it was made: %d", got)
			}
		})
	}
	callers.Wait()

	platform.controlPlaneIsDown(true)
	if got := status(newKey("third")); got != http.StatusServiceUnavailable {
		t.Errorf("a key that cannot be checked: %d", got)
	}
	if got := status(newKey("second")); got != http.StatusOK {
		t.Errorf("a known key without the control plane: %d", got)
	}
}

// Somebody opens the playground of the console, and has no key.
func TestAPersonWithAPass(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	signer := ed25519.NewKeyFromSeed([]byte(strings.Repeat("p", ed25519.SeedSize)))
	encode := base64.RawURLEncoding.EncodeToString
	content := encode([]byte(`{"alg":"EdDSA","typ":"tomato-pass+jwt","kid":"signer"}`)) + "." +
		encode(fmt.Appendf(nil, `{"sub":"asha","team":"team","exp":%d}`, time.Now().Add(5*time.Minute).Unix()))
	pass := content + "." + encode(ed25519.Sign(signer, []byte(content)))
	expect := func(when string, expected int) {
		t.Helper()
		if got := platform.status(pass); got != expected {
			t.Errorf("%s: got %d", when, got)
		}
	}

	expect("before anybody knows the signer", http.StatusUnauthorized)
	platform.change(func(document *config.Document) {
		document.PassKeys = []config.PassKeyDocument{{ID: "signer", PublicKey: signer.Public().(ed25519.PublicKey)}}
	})
	expect("somebody who is not in the team", http.StatusForbidden)
	platform.change(func(document *config.Document) {
		document.Roles = append(document.Roles, config.RoleDocument{ID: "developer", Permissions: []string{"development_keys.create"}})
		document.Members = []config.MemberDocument{{TeamID: "team", PersonID: "asha", RoleID: "developer", Access: 1}}
	})
	expect("a developer", http.StatusOK)

	platform.waitForListeners(1)
	platform.change(func(document *config.Document) { document.Members[0].RoleID = "role" })
	platform.redis.Publish("tomato:settings:changed", "a version")
	eventually(t, "somebody who lost the role is refused", func() bool { return platform.status(pass) == http.StatusForbidden })
}

func TestACallerWhoLeavesFreesTheirPlace(t *testing.T) {
	platform := startPlatform(t, api.Limits{Requests: 1, RequestsPerTeam: 1, BodyBytes: 1 << 20}, "a/mock-timeout")
	ctx, leave := context.WithTimeout(t.Context(), 200*time.Millisecond)
	defer leave()
	if _, err := platform.ask(ctx, newKey("first"), "auto", false); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("got %v", err)
	}
	// The place is free as soon as the gateway notices, long before the provider's ten seconds are over.
	for range 50 {
		response, err := platform.ask(t.Context(), newKey("first"), "a/unknown", false, "X-Tomato-Chaos", "fail-provider=a")
		if err != nil {
			t.Fatal(err)
		}
		body, _ := io.ReadAll(response.Body)
		response.Body.Close()
		if strings.Contains(string(body), "all_providers_failed") {
			return // it had a place
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Error("the place was never freed")
}

func TestStoppingLosesNoAnswer(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "a/mock-ok")
	response, err := platform.ask(t.Context(), newKey("first"), "auto", true)
	if err != nil {
		t.Fatal(err)
	}
	platform.stopGateway()

	for platform.ready() == http.StatusOK { // until the load balancer would notice
		time.Sleep(5 * time.Millisecond)
	}
	late, err := platform.ask(t.Context(), newKey("first"), "auto", true)
	if err != nil {
		t.Fatalf("a request during the pause was lost: %v", err)
	}
	if seen := readStream(response, time.Now()); !seen.isWhole {
		t.Error("the open answer was cut off")
	}
	if seen := readStream(late, time.Now()); !seen.isWhole {
		t.Error("the answer that began during the pause was cut off")
	}
	select {
	case err := <-platform.stopped:
		if err != nil {
			t.Errorf("it stopped with %v", err)
		}
	// Go waits five seconds for a connection that was opened and has not asked anything yet, and clients open spare ones.
	case <-time.After(10 * time.Second):
		t.Error("it does not stop")
	}
	if _, err := platform.ask(t.Context(), newKey("first"), "auto", false); err == nil {
		t.Error("it still answers")
	}
}

// What an evaluator does: list the providers, create a team, and ask with every provider failing in turn.
func TestAnEvaluatorsVisit(t *testing.T) {
	platform := startPlatform(t, manyPlaces, "one/mock-ok", "two/mock-ok")
	providers := struct {
		Providers []string `json:"providers"`
	}{}
	response, err := http.Get("http://" + platform.address + "/api/eval/providers")
	readJSON(t, response, err, &providers)
	if !slices.Equal(providers.Providers, []string{"one", "two"}) {
		t.Fatalf("the providers are %v", providers.Providers)
	}

	team := struct {
		Key string `json:"api_key"`
	}{}
	response, err = http.Post("http://"+platform.address+"/api/eval/team", "application/json", nil)
	readJSON(t, response, err, &team)
	for _, failing := range providers.Providers {
		response, err := platform.ask(t.Context(), team.Key, "auto", false, "X-Tomato-Chaos", "fail-provider="+failing)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if by := response.Header.Get("X-Tomato-Provider"); response.StatusCode != http.StatusOK || by == failing {
			t.Errorf("with %s failing: status %d from %s", failing, response.StatusCode, by)
		}
	}

	platform.controlPlaneIsDown(true)
	response, err = http.Post("http://"+platform.address+"/api/eval/team", "application/json", nil)
	if err != nil {
		t.Fatal(err)
	}
	response.Body.Close()
	if response.StatusCode != http.StatusServiceUnavailable {
		t.Errorf("without a control plane: status %d", response.StatusCode)
	}
}

func readJSON(t *testing.T, response *http.Response, err error, into any) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if err := json.NewDecoder(response.Body).Decode(into); err != nil || response.StatusCode != http.StatusOK {
		t.Fatalf("status %d, %v", response.StatusCode, err)
	}
}
