package config

import (
	"context"
	"encoding/base64"
	"log/slog"
	"os"
	"strings"
	"testing"

	"tomato-ai-platform/gateway/internal/chat"
	"tomato-ai-platform/gateway/internal/providers"
	"tomato-ai-platform/gateway/internal/sealed"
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
type pretendProvider struct{ name, baseURL, key, workspace string }

func (provider pretendProvider) Name() string { return provider.name }

func (provider pretendProvider) Stream(context.Context, chat.Request) (providers.Stream, error) {
	panic("nobody asks it in these tests")
}

func connect(provider ProviderDocument, secrets Secrets) providers.Provider {
	return pretendProvider{provider.Name, provider.BaseURL, secrets.Key, secrets.Headers["X-Workspace"]}
}

// allKeys is an environment in which every provider has a key.
func allKeys(name string) string { return "value of " + name }

// ourBox opens the secrets of the account "own-server" in the example. They were sealed with 32 times the letter k.
func ourBox() *sealed.Box {
	box, err := sealed.NewBox(base64.StdEncoding.EncodeToString([]byte(strings.Repeat("k", 32))))
	if err != nil {
		panic(err)
	}
	return box
}

func prepareWithAllKeys(document Document) (*Settings, error) {
	return Prepare(document, Credentials{Getenv: allKeys, Box: ourBox()}, connect)
}

func prepareExample(t *testing.T) *Settings {
	t.Helper()
	settings, err := prepareWithAllKeys(readExample(t))
	if err != nil {
		t.Fatal(err)
	}
	return settings
}
