// The gateway: the one door through which all teams reach all LLM providers.
//
// This file only reads the settings and starts. The parts are connected in internal/startup.
package main

import (
	"context"
	"log/slog"
	"os"
	"os/signal"
	"syscall"

	"tomato-ai-platform/gateway/internal/startup"
)

func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, nil)))

	settings, err := startup.ReadSettings(os.Getenv)
	if err != nil {
		slog.Error("the settings are wrong", "error", err)
		os.Exit(1)
	}

	// ctx ends when somebody presses Ctrl+C or Docker says stop. A second signal ends the program at once.
	ctx, forget := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	context.AfterFunc(ctx, forget)

	if err := startup.Run(ctx, settings, os.Getenv); err != nil {
		slog.Error("the gateway stopped", "error", err)
		os.Exit(1)
	}
}
