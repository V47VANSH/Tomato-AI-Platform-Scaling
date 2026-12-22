// The mock provider: a pretend LLM provider for tests. It answers in a known way after a known time.
//
// This file only reads the settings and starts the server. The work is in internal/mockprovider.
package main

import (
	"log/slog"
	"net/http"
	"os"
	"time"

	"tomato-ai-platform/gateway/internal/mockprovider"
)

func main() {
	// Every service writes its log as JSON lines to standard output (docs/decisions/0026).
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))

	settings, err := mockprovider.ReadSettings(os.Getenv)
	if err != nil {
		slog.Error("the settings are wrong", "error", err)
		os.Exit(1)
	}

	server := &http.Server{
		Addr:    settings.Address,
		Handler: mockprovider.NewServer(settings),
		// Without a limit, a caller that sends its headers very slowly would hold a connection forever.
		ReadHeaderTimeout: 5 * time.Second,
	}

	slog.Info("mock provider is starting", "address", settings.Address,
		"first_word_delay", settings.FirstWordDelay.String(), "word_delay", settings.WordDelay.String())

	// ListenAndServe keeps running until something goes wrong, so reaching the next line is always an error.
	err = server.ListenAndServe()
	slog.Error("mock provider stopped", "error", err)
	os.Exit(1)
}
