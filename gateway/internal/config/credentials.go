package config

import (
	"encoding/json/v2"
	"fmt"
	"log/slog"

	"tomato-ai-platform/gateway/internal/sealed"
)

// Credentials is where the keys of the providers are.
type Credentials struct {
	Getenv func(name string) string // those of the built-in ones
	Box    *sealed.Box              // opens those from the console, which come with the settings
}

// Secrets prove to a provider that we may ask it.
type Secrets struct {
	Key     string            // empty: it needs none
	Headers map[string]string // what some servers want besides the key
}

// find returns the secrets of a provider. false: we do not have them, so the provider is switched off. All others go on,
// because one wrong key must not keep new settings away from every team.
func (credentials Credentials) find(provider ProviderDocument) (secrets Secrets, areThere bool) {
	if provider.CredentialEnv != nil {
		key := credentials.Getenv(*provider.CredentialEnv)
		return Secrets{Key: key}, key != ""
	}
	secrets, err := credentials.open(provider)
	if err != nil {
		slog.Error("the key of a provider account cannot be opened, so it is switched off", "provider", provider.Name, "error", err)
	}
	return secrets, err == nil
}

// open reads what somebody typed into the console. It opens only together with the address that it was typed in for.
func (credentials Credentials) open(provider ProviderDocument) (secrets Secrets, err error) {
	if provider.CredentialSealed != nil {
		if secrets.Key, err = credentials.Box.OpenCredential(*provider.CredentialSealed, provider.BaseURL); err != nil {
			return Secrets{}, err
		}
	}
	if provider.HeadersSealed != nil {
		text, err := credentials.Box.OpenCredential(*provider.HeadersSealed, provider.BaseURL)
		if err != nil {
			return Secrets{}, err
		}
		if json.Unmarshal([]byte(text), &secrets.Headers) != nil {
			return Secrets{}, fmt.Errorf("its headers are not readable") // the error itself could repeat them
		}
	}
	return secrets, nil
}
