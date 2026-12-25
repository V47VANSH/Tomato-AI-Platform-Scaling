// The gateway for tools: one door to all servers with tools, for programs that speak the Model Context Protocol.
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

	settings, err := startup.ReadToolSettings(os.Getenv)
	if err != nil {
		slog.Error("the settings are wrong", "error", err)
		os.Exit(1)
	}

	// ctx ends when somebody presses Ctrl+C or Docker says stop. A second signal ends the program at once.
	ctx, forget := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	context.AfterFunc(ctx, forget)

	if err := startup.RunTools(ctx, settings, os.Getenv); err != nil {
		slog.Error("the gateway for tools stopped", "error", err)
		os.Exit(1)
	}
}
