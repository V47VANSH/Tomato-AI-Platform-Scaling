package gateway_test

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/api"
	"tomato-ai-platform/gateway/internal/config"
)

// Web services that are no models. The one here answers with everything that it got.

const priceOfACall = 250_000 // ₹0.25

func echo(response http.ResponseWriter, request *http.Request) {
	body, _ := io.ReadAll(request.Body)
	response.Header().Set("Set-Cookie", "session=of-the-company")
	switch request.URL.Path {
	case "/api/broken":
		response.WriteHeader(http.StatusInternalServerError)
	case "/api/wrong-key":
		response.WriteHeader(http.StatusUnauthorized)
		_, _ = io.WriteString(response, "the key of account 4711 has ended")
	case "/api/places/nowhere":
		response.WriteHeader(http.StatusNotFound)
	}
	_, _ = io.WriteString(response, request.Method+" "+request.RequestURI+" "+request.Header.Get("Authorization")+" "+request.Header.Get("X-Api-Key")+" "+string(body))
}

func startWithService(t *testing.T, limits api.Limits) (platform *platform, calls *int) {
	t.Helper()
	calls = new(int)
	service := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, request *http.Request) {
		*calls++
		echo(response, request)
	}))
	t.Cleanup(service.Close)
	platform = newPlatform(t, limits, "a/mock-ok")
	document := &platform.document
	for account, level := range map[string]string{"tools": "internal", "messenger": "confidential"} {
		document.Providers = append(document.Providers, config.ProviderDocument{Name: account, Format: "web_service", DataLevel: level, BaseURL: service.URL + "/api"})
	}
	for name, call := range map[string]string{
		"tools/search": "POST /search", "tools/places": "GET /places/", "tools/broken": "POST /broken", "tools/wrong-key": "POST /wrong-key",
		"messenger/send": "POST /send", "tools/hidden": "POST /hidden",
	} {
		account, _, _ := strings.Cut(name, "/")
		document.Models = append(document.Models, config.ModelDocument{ID: name, Name: name, Kind: "service", Provider: account, UpstreamName: call, ContextWindow: 1, CallPrice: priceOfACall})
		if name != "tools/hidden" { // that one was given to nobody
			document.Everyone = append(document.Everyone, config.NameDocument{Kind: "model", ID: name, Name: name})
		}
	}
	platform.startGateway()
	platform.waitUntilReady()
	return platform, calls
}

func (platform *platform) get(path string) (status int, header http.Header, answer string) {
	platform.t.Helper()
	request, err := http.NewRequestWithContext(platform.t.Context(), http.MethodGet, "http://"+platform.address+path, http.NoBody)
	if err != nil {
		platform.t.Fatal(err)
	}
	request.Header.Set("Authorization", "Bearer "+newKey("first"))
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		platform.t.Fatal(err)
	}
	defer response.Body.Close()
	text, _ := io.ReadAll(response.Body)
	return response.StatusCode, response.Header, string(text)
}

func TestACallReachesAWebService(t *testing.T) {
	platform, _ := startWithService(t, manyPlaces)
	status, header, answer := platform.post("/v1/services/tools/search?top=3", newKey("first"), `{"query": "rice"}`, "X-Api-Key", "of the caller", "Cookie", "a=b")
	if expected := `POST /api/search?top=3   {"query": "rice"}`; status != http.StatusOK || answer != expected {
		t.Errorf("got %d %q, expected %q", status, answer, expected)
	}
	if header.Get("Set-Cookie") != "" || header.Get("X-Content-Type-Options") != "nosniff" || header.Get("X-Tomato-Provider") != "tools" {
		t.Errorf("got the headers %v", header)
	}
	if status, _, answer := platform.get("/v1/services/tools/places/ch%C4%ABn/caf%C3%A9%20one?near=me"); status != http.StatusOK || answer != "GET /api/places/ch%C4%ABn/caf%C3%A9%20one?near=me   " {
		t.Errorf("got %d %q", status, answer)
	}
	// A refusal by the service itself is for the caller, and costs nothing.
	if status, _, _ := platform.get("/v1/services/tools/places/nowhere"); status != http.StatusNotFound {
		t.Errorf("got %d", status)
	}
	_, _, services := platform.get("/v1/services")
	_, _, models := platform.get("/v1/models")
	if !strings.Contains(services, `"tools/search"`) || strings.Contains(services, "hidden") || strings.Contains(services, "mock-ok") || strings.Contains(models, "tools/") {
		t.Errorf("the lists are %s and %s", services, models)
	}

	platform.stopAndSettle()
	var costs int64
	for _, record := range platform.usage() {
		costs += record.Cost
	}
	if costs != 2*priceOfACall {
		t.Errorf("three calls cost %d", costs)
	}
}

func TestOnlyWhatWasApprovedIsCalled(t *testing.T) {
	platform, calls := startWithService(t, manyPlaces)
	for _, path := range []string{
		"/v1/services/tools/search",             // is approved for POST
		"/v1/services/tools/places/%2e%2e/keys", // leaves its folder
		"/v1/services/tools/places/a%2F..%2F..%2Fkeys",
		"/v1/services/tools/places/%5C..%5Ckeys",
		"/v1/services/tools/unknown",
		"/v1/services/a/mock-ok",
	} {
		if status, _, answer := platform.get(path); status != http.StatusBadRequest {
			t.Errorf("%s: got %d %s", path, status, answer)
		}
	}
	for path, expected := range map[string]int{
		"/v1/services/tools/search/more": http.StatusBadRequest, // nothing can follow it
		"/v1/services/tools/hidden":      http.StatusBadRequest, // of somebody else, so it looks like one that does not exist
	} {
		if status, _, answer := platform.post(path, newKey("first"), "{}"); status != expected {
			t.Errorf("%s: got %d %s", path, status, answer)
		}
	}
	if status, _, answer := platform.post("/v1/chat/completions", newKey("first"), `{"model": "tools/search", "messages": [{"role": "user", "content": "hi"}]}`); status != http.StatusBadRequest {
		t.Errorf("a chat with a web service: got %d %s", status, answer)
	}
	if *calls != 0 {
		t.Errorf("%d calls reached the service", *calls)
	}
}

func TestPersonalDataOnlyGoesToServicesThatMayGetIt(t *testing.T) {
	platform, calls := startWithService(t, manyPlaces)
	for _, body := range []string{`{"to": "Call 98765 43210"}`, "\x89PNG\x00\x01"} {
		if status, _, answer := platform.post("/v1/services/tools/search", newKey("first"), body); status != http.StatusForbidden || !strings.Contains(answer, "confidential") {
			t.Errorf("%q: got %d %s", body, status, answer)
		}
	}
	if status, _, _ := platform.post("/v1/services/tools/search?to=98765%2043210", newKey("first"), "{}"); status != http.StatusForbidden {
		t.Errorf("a number in the address: got %d", status)
	}
	if *calls != 0 {
		t.Error("the service got personal data")
	}
	if status, _, answer := platform.post("/v1/services/messenger/send", newKey("first"), `{"to": "Call 98765 43210"}`); status != http.StatusOK || !strings.Contains(answer, "98765 43210") {
		t.Errorf("the messenger needs the number: got %d %s", status, answer)
	}
}

func TestACallIsNeverRepeated(t *testing.T) {
	platform, calls := startWithService(t, manyPlaces)
	if status, _, _ := platform.post("/v1/services/tools/broken", newKey("first"), "{}"); status != http.StatusServiceUnavailable || *calls != 1 {
		t.Errorf("got %d after %d calls", status, *calls)
	}
	if status, _, answer := platform.post("/v1/services/tools/wrong-key", newKey("first"), "{}"); status != http.StatusServiceUnavailable || strings.Contains(answer, "4711") {
		t.Errorf("got %d %s", status, answer)
	}
	platform.stopAndSettle()
	for _, record := range platform.usage() {
		if record.Cost != 0 {
			t.Errorf("a failed call costs %d", record.Cost)
		}
	}
}
