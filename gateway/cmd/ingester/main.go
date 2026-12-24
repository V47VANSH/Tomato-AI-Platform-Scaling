// The ingester: brings usage and traces from Redis into the databases.
//
// This file only reads the settings and starts. The work is in internal/ingester.
package main

import (
	"context"
	"log/slog"
	"os"
	"os/signal"
	"syscall"

	"tomato-ai-platform/gateway/internal/ingester"
)

func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))

	settings, err := ingester.ReadSettings(os.Getenv)
	if err != nil {
		slog.Error("the settings are wrong", "error", err)
		os.Exit(1)
	}

	// ctx ends when somebody presses Ctrl+C or Docker says stop.
	ctx, forget := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer forget()

	if err := ingester.Run(ctx, settings); err != nil {
		slog.Error("the ingester stopped", "error", err)
		os.Exit(1)
	}
}
