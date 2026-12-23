package config

import (
	"context"
	"log/slog"
	"os"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
)

// What the example of the contract contains.
const (
	version    = "5f3c3d7e-0b52-4d2a-9a55-3f1b8a4b7c10"
	realTeam   = "01900000-0000-7000-8000-000000000501"
	testTeam   = "01900000-0000-7000-8000-000000000502"
	realKey    = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
	personsKey = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
)

// TestMain runs before all tests of this folder. It keeps their output readable.
func TestMain(m *testing.M) {
	slog.SetDefault(slog.New(slog.DiscardHandler))
	m.Run()
}

func readExample(t *testing.T) Document {
	t.Helper()
	text, err := os.ReadFile("../../../contracts/settings.v1.example.json")
	if err != nil {
		t.Fatal(err)
	}
	document, err := ReadDocument(text)
	if err != nil {
		t.Fatal(err)
	}
	return document
}

// pretendProvider only remembers how it was connected.
type pretendProvider struct{ name, baseURL, key string }

func (provider pretendProvider) Name() string { return provider.name }

func (provider pretendProvider) Stream(context.Context, chat.Request) (providers.Stream, error) {
	panic("nobody asks it in these tests")
}

func connect(name, baseURL, key string) providers.Provider {
	return pretendProvider{name, baseURL, key}
}

// allKeys is an environment in which every provider has a key.
func allKeys(name string) string { return "value of " + name }

func prepareWithAllKeys(document Document) (*Settings, error) {
	return Prepare(document, allKeys, connect)
}

func prepareExample(t *testing.T) *Settings {
	t.Helper()
	settings, err := prepareWithAllKeys(readExample(t))
	if err != nil {
		t.Fatal(err)
	}
	return settings
}
