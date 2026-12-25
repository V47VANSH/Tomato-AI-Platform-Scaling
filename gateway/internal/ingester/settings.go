package ingester

import "fmt"

// Settings are read from the environment when the ingester starts.
type Settings struct {
	Address           string // of our door
	Database          string // the main one, with the ledger
	TelemetryDatabase string
	Redis             string // with the usage and the budgets
	TraceRedis        string
	Token             string // with which gateways send their journal
	OtherSystem       string // for monitoring, which gets a copy of the traces. Empty: none
	OtherHeaders      string // with its key
}

// ReadSettings gets the function that reads one variable, so that a test can use its own.
func ReadSettings(getenv func(name string) string) (Settings, error) {
	var missing error
	read := func(name, otherwise string) string {
		if text := getenv(name); text != "" {
			return text
		}
		if otherwise == "" && missing == nil {
			missing = fmt.Errorf("%s is not set", name)
		}
		return otherwise
	}
	settings := Settings{
		Address:           read("INGESTER_ADDRESS", "127.0.0.1:8091"),
		Database:          read("INGESTER_DATABASE_URL", ""),
		TelemetryDatabase: read("INGESTER_TELEMETRY_DATABASE_URL", ""),
		Redis:             read("REDIS_LIMITS_URL", "redis://127.0.0.1:6380/0"),
		TraceRedis:        read("REDIS_QUEUE_URL", "redis://127.0.0.1:6380/1"),
		Token:             read("TOMATO_JOURNAL_TOKEN", ""),
		OtherSystem:       getenv("OTEL_EXPORTER_OTLP_ENDPOINT"),
		OtherHeaders:      getenv("OTEL_EXPORTER_OTLP_HEADERS"),
	}
	return settings, missing
}
