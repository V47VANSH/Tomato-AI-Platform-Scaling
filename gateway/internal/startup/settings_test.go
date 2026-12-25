package startup

import (
	"strings"
	"testing"
	"time"

	"tomato-ai-platform/gateway/internal/api"
)

func read(changes map[string]string) (Settings, error) {
	return ReadSettings(func(name string) string { return changes[name] })
}

func TestTheDefaults(t *testing.T) {
	settings, err := read(map[string]string{"TOMATO_GATEWAY_TOKEN": "a token", "TOMATO_ENCRYPTION_KEY": "a key", "TOMATO_JOURNAL_TOKEN": "j"})
	expected := Settings{
		Address: "127.0.0.1:8090", ControlPlane: "http://127.0.0.1:8001", Token: "a token",
		Redis: "redis://127.0.0.1:6380/0", TraceRedis: "redis://127.0.0.1:6380/1", TracesWaiting: 5000, EncryptionKeys: "a key", StateFolder: ".state",
		Ingester: "http://127.0.0.1:8091", JournalToken: "j", Embedder: "http://127.0.0.1:8300", LongestCacheSearch: 100 * time.Millisecond,
		Limits:           api.Limits{Requests: 500, RequestsPerTeam: 300, BodyBytes: 268_435_456},
		RequestsPerModel: 400, PauseBeforeStopping: 5 * time.Second, TestRoute: "default",
		Gateways: 2, TestAllowance: 1_000_000_000,
	}
	if err != nil || settings != expected {
		t.Errorf("got %+v and %v", settings, err)
	}
}

func TestEverythingCanBeChosen(t *testing.T) {
	settings, err := read(map[string]string{
		"TOMATO_GATEWAY_TOKEN": "a token", "GATEWAY_ADDRESS": ":1", "GATEWAY_CONTROL_PLANE": "http://x", "GATEWAY_REQUESTS": "1",
		"GATEWAY_REQUESTS_PER_TEAM": "2", "GATEWAY_REQUESTS_PER_MODEL": "3", "GATEWAY_BODY_MEGABYTES": "4", "GATEWAY_PAUSE_BEFORE_STOPPING": "0s",
		"TOMATO_EVAL_HOOKS": "1", "TOMATO_EVAL_ROUTE": "test", "GATEWAY_BEHIND_PROXY": "1",
		"TOMATO_ENCRYPTION_KEY": "a key", "TOMATO_JOURNAL_TOKEN": "j", "REDIS_LIMITS_URL": "redis://y", "REDIS_QUEUE_URL": "redis://z", "GATEWAY_TRACES_WAITING": "7", "TOMATO_STATE_DIR": "/state",
		"GATEWAY_COPIES": "4", "TOMATO_ALLOW_PRIVATE_URLS": "1", "GATEWAY_INGESTER": "http://i", "GATEWAY_EMBEDDER": "http://e", "GATEWAY_LONGEST_CACHE_SEARCH": "2s", "GATEWAY_CACHE_DATABASE_URL": "postgresql://d", "TOMATO_EVAL_ALLOWANCE_INR": "3",
	})
	expected := Settings{
		Address: ":1", ControlPlane: "http://x", Token: "a token", Redis: "redis://y", TraceRedis: "redis://z", TracesWaiting: 7, EncryptionKeys: "a key", StateFolder: "/state", Ingester: "http://i", JournalToken: "j", Embedder: "http://e", LongestCacheSearch: 2 * time.Second, CacheDatabase: "postgresql://d",
		Limits: api.Limits{Requests: 1, RequestsPerTeam: 2, BodyBytes: 4 << 20}, RequestsPerModel: 3,
		AllowsPrivateURLs: true, HasTestHooks: true, TestRoute: "test", IsBehindProxy: true, Gateways: 4, TestAllowance: 3_000_000,
	}
	if err != nil || settings != expected {
		t.Errorf("got %+v and %v", settings, err)
	}
}

func TestWrongSettings(t *testing.T) {
	cases := []struct{ name, value string }{
		{"TOMATO_GATEWAY_TOKEN", ""}, {"TOMATO_ENCRYPTION_KEY", ""}, {"TOMATO_JOURNAL_TOKEN", ""},
		{"GATEWAY_REQUESTS", "0"}, {"GATEWAY_REQUESTS", "many"}, {"GATEWAY_REQUESTS_PER_TEAM", "-1"},
		{"GATEWAY_COPIES", "0"}, {"GATEWAY_TRACES_WAITING", "-1"}, {"TOMATO_EVAL_ALLOWANCE_INR", "-5"}, {"GATEWAY_REQUESTS_PER_MODEL", "1.5"}, {"GATEWAY_BODY_MEGABYTES", "x"},
		{"GATEWAY_PAUSE_BEFORE_STOPPING", "5"}, {"GATEWAY_PAUSE_BEFORE_STOPPING", "-1s"}, {"GATEWAY_LONGEST_CACHE_SEARCH", "100"},
		{"TOMATO_EVAL_HOOKS", "no"}, {"GATEWAY_BEHIND_PROXY", "true"}, {"TOMATO_ALLOW_PRIVATE_URLS", "yes"},
	}
	for _, testCase := range cases {
		changes := map[string]string{"TOMATO_GATEWAY_TOKEN": "a token", "TOMATO_ENCRYPTION_KEY": "a key", "TOMATO_JOURNAL_TOKEN": "j"}
		changes[testCase.name] = testCase.value
		if _, err := read(changes); err == nil || !strings.Contains(err.Error(), testCase.name) {
			t.Errorf("%s=%q: got %v", testCase.name, testCase.value, err)
		}
	}
}

func TestASwitchThatIsSetToZeroIsOff(t *testing.T) {
	settings, err := read(map[string]string{"TOMATO_GATEWAY_TOKEN": "a token", "TOMATO_ENCRYPTION_KEY": "a key", "TOMATO_JOURNAL_TOKEN": "j", "TOMATO_EVAL_HOOKS": "0"})
	if err != nil || settings.HasTestHooks {
		t.Errorf("got %+v and %v", settings, err)
	}
}

func TestTheFirstProblemIsNamed(t *testing.T) {
	_, err := read(map[string]string{"TOMATO_GATEWAY_TOKEN": "a token", "GATEWAY_REQUESTS": "x"}) // and no encryption key
	if err == nil || !strings.Contains(err.Error(), "TOMATO_ENCRYPTION_KEY") {
		t.Errorf("got %v", err)
	}
}
