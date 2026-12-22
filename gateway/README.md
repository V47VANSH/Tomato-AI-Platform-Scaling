# gateway (Go)

Four programs from one Go module:

| Program | Job |
|---|---|
| `cmd/gateway` | Serves LLM requests and receives the evaluators' [test hooks](../docs/decisions/0028-test-hooks-v1.md). The only service callers wait for |
| `cmd/ingester` | Moves usage and traces from Redis to Postgres |
| `cmd/mcpgateway` | Checks, forwards and records tool calls, and offers the platform's own MCP tools |
| `cmd/mockprovider` | A predictable fake provider: fixed delay, chosen failures, and a log of what it received |

**May depend on:** Redis, the embedder, the `cache` schema, the control plane's settings snapshot.
**Must not:** read the `control` schema, or make a caller wait for telemetry.

Module layout and interfaces: [architecture](../docs/architecture-v1.md#gateway-modules).

**Built so far:** the [mock provider](internal/mockprovider/README.md). Read it first; it is the smallest program here.

## Rules for the code here

- Use the standard library first: `net/http`, `log/slog`, `encoding/json`, `testing`. A new dependency needs a reason in the commit.
- `cmd/<program>/main.go` only reads settings, connects the parts and starts. The work is in `internal/`.

## Commands

Run them in this folder.

| Command | Does |
|---|---|
| `go test ./internal/...` | The unit tests, beside the code. `./...` means this folder and all below it |
| `go test ./tests/...` | The integration tests: they compile the finished program, start it and call it over the network |
| `go test -cover ./internal/...` | Also says how much of the code the tests reached |
| `go vet ./...` | Finds likely mistakes |
| `gofmt -l .` | Lists files that are not formatted; `gofmt -w .` formats them |
| `go run ./cmd/mockprovider` | Starts the mock provider on port 8900. `docker compose up` in the main folder does so too, so stop that one first |
| `docker build --build-arg PROGRAM=mockprovider .` | Builds the image of one program |
