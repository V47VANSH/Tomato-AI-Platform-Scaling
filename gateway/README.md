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

Module layout and interfaces: [architecture](../docs/architecture-v1.md#gateway-modules). Not implemented yet.

## Starting point for the first code

- Module name: `tomato-ai-platform/gateway`. Go 1.27.
- Use the standard library first: `net/http`, `log/slog`, `encoding/json`, `testing`. A new dependency needs a reason in the commit.
- `cmd/<program>/main.go` only reads settings, connects the parts and starts. The work is in `internal/`.

The mock provider lives in `internal/mockprovider/` and listens on port 8900:

| Address | Does |
|---|---|
| `POST /v1/chat/completions` | Answers in the OpenAI format, plain or streamed. If the request has `tools`, it can answer with a tool call |
| `GET /mock/requests` | Lists the requests it received, so a test can prove that personal data never arrived |
| `DELETE /mock/requests` | Clears that list |
| `GET /health` | Says it is running |

The model name in a request chooses the behaviour, so tests can run side by side without shared settings: `mock-ok`, `mock-tool-call`,
`mock-error-429`, `mock-error-500`, `mock-timeout`, `mock-breaks-midway`. The delays before the first word and between words are settings,
because the load test must know them exactly.
