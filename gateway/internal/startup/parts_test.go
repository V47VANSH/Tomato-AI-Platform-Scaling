package startup

import (
	"strings"
	"testing"
	"time"
)

func TestTheCacheIsAChoice(t *testing.T) {
	found := &parts{}
	if answers, err := connectCache(t.Context(), Settings{}, found); answers != nil || err != nil {
		t.Errorf("without an address: got %v and %v", answers, err)
	}

	// Nobody listens there. A gateway starts anyway, and every question is new.
	settings := Settings{CacheDatabase: "postgresql://gateway:x@127.0.0.1:1/tomato", LongestCacheSearch: time.Second}
	answers, err := connectCache(t.Context(), settings, found)
	if answers == nil || err != nil {
		t.Errorf("with a database that is down: got %v and %v", answers, err)
	}
	found.close()

	settings.CacheDatabase = "postgresql://gateway:hunter2x@host:not-a-port/tomato"
	_, err = connectCache(t.Context(), settings, found)
	if err == nil || !strings.Contains(err.Error(), "GATEWAY_CACHE_DATABASE_URL") || strings.Contains(err.Error(), "hunter2x") {
		t.Errorf("with a wrong address: got %v", err)
	}
}
