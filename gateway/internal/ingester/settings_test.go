package ingester

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"testing"

	"github.com/jackc/pgx/v5/pgconn"
)

func TestTheSettings(t *testing.T) {
	needed := map[string]string{"INGESTER_DATABASE_URL": "a", "INGESTER_TELEMETRY_DATABASE_URL": "b", "TOMATO_JOURNAL_TOKEN": "c"}
	read := func(name string) string { return needed[name] }
	expected := Settings{
		Address: "127.0.0.1:8091", Database: "a", TelemetryDatabase: "b", Token: "c", Redis: "redis://127.0.0.1:6380/0", TraceRedis: "redis://127.0.0.1:6380/1",
	}
	if settings, err := ReadSettings(read); err != nil || settings != expected {
		t.Errorf("got %+v and %v", settings, err)
	}
	needed["INGESTER_ADDRESS"], needed["REDIS_LIMITS_URL"], needed["REDIS_QUEUE_URL"] = "d", "e", "f"
	if settings, err := ReadSettings(read); err != nil || settings != (Settings{"d", "a", "b", "e", "f", "c", "", ""}) {
		t.Errorf("got %+v and %v", settings, err)
	}
	for _, name := range []string{"INGESTER_DATABASE_URL", "INGESTER_TELEMETRY_DATABASE_URL", "TOMATO_JOURNAL_TOKEN"} {
		_, err := ReadSettings(func(asked string) string {
			if asked == name {
				return ""
			}
			return "x"
		})
		if err == nil || !strings.Contains(err.Error(), name) {
			t.Errorf("without %s: %v", name, err)
		}
	}
}

func TestAWrongAddressIsNotRepeated(t *testing.T) {
	good := Settings{Address: "127.0.0.1:0", Database: "postgresql://u:hunter2@127.0.0.1:1/x", TelemetryDatabase: "postgresql://u:hunter2@127.0.0.1:1/x", Redis: "redis://127.0.0.1:1", TraceRedis: "redis://127.0.0.1:1"}
	for name, change := range map[string]func(*Settings){
		"REDIS_LIMITS_URL":                func(settings *Settings) { settings.Redis = "redis://:hunter2@x:y" },
		"REDIS_QUEUE_URL":                 func(settings *Settings) { settings.TraceRedis = "redis://:hunter2@x:y" },
		"INGESTER_DATABASE_URL":           func(settings *Settings) { settings.Database = "postgresql://u:hunter2@x:y" },
		"INGESTER_TELEMETRY_DATABASE_URL": func(settings *Settings) { settings.TelemetryDatabase = "postgresql://u:hunter2@x:y" },
	} {
		settings := good
		change(&settings)
		err := Run(t.Context(), settings)
		if err == nil || !strings.Contains(err.Error(), name) || strings.Contains(err.Error(), "hunter2") {
			t.Errorf("%s: %v", name, err)
		}
	}
}

func TestWhichErrorsAreFinal(t *testing.T) {
	for code, isFinal := range map[string]bool{"22P02": true, "22P05": true, "23502": true, "23514": true, "40001": false, "55P03": false, "57014": false, "42883": false} {
		err := asRefusal(fmt.Errorf("query: %w", &pgconn.PgError{Code: code}))
		refusal, isRefusal := errors.AsType[*Refusal](err)
		if isRefusal != isFinal || isRefusal && !strings.Contains(refusal.Error(), code) {
			t.Errorf("%s: got %v", code, err)
		}
	}
	if asRefusal(nil) != nil || !errors.Is(asRefusal(context.Canceled), context.Canceled) {
		t.Error("another error was changed")
	}
}
