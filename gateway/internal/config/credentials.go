package config

import (
	"log/slog"

	"tomato-ai-platform/gateway/internal/sealed"
)

// Credentials is where the keys of the providers are.
type Credentials struct {
	Getenv func(name string) string // those of the built-in ones
	Box    *sealed.Box              // opens those of custom models, which come with the settings
}

// find returns the key of a provider, which is empty if it needs none. false: we do not have it, so the provider is switched
// off. All others go on, because one wrong key must not keep new settings away from every team.
func (credentials Credentials) find(provider ProviderDocument) (key string, isThere bool) {
	switch {
	case provider.CredentialEnv != nil:
		key = credentials.Getenv(*provider.CredentialEnv)
		return key, key != ""
	case provider.CredentialSealed != nil:
		key, err := credentials.Box.OpenCredential(*provider.CredentialSealed, provider.BaseURL)
		if err != nil {
			slog.Error("the key of a custom model cannot be opened, so it is switched off", "provider", provider.Name, "error", err)
		}
		return key, err == nil
	default:
		return "", true
	}
}
