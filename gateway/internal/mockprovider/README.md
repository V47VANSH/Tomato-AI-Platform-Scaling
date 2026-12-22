# mockprovider

A pretend LLM provider for tests: it speaks the OpenAI format and always behaves in a known way.

Start it from `gateway/` with `go run ./cmd/mockprovider`, then open http://localhost:8900/health.

## Files, in reading order

| File | Job |
|---|---|
| `server.go` | Connects each address to the function that answers it |
| `settings.go` | Reads the settings below |

Each `_test.go` file tests the file it is named after.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `MOCK_PROVIDER_ADDRESS` | `127.0.0.1:8900` | Where it listens. The default can be reached only from the same computer |
| `MOCK_PROVIDER_FIRST_WORD_DELAY` | `200ms` | Time before the first word |
| `MOCK_PROVIDER_WORD_DELAY` | `20ms` | Time between words |
