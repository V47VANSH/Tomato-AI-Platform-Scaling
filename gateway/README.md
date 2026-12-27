# gateway (Go)

Four programs from one Go module:

| Program | Job |
|---|---|
| `cmd/gateway` | Serves LLM requests and receives the evaluators' [test hooks](../docs/decisions/0028-test-hooks-v1.md). The only service callers wait for |
| `cmd/ingester` | Moves usage and traces from Redis to Postgres |
| `cmd/mcpgateway` | Checks, forwards and records calls of tools ([decision](../docs/decisions/0053-tool-servers-v1.md)) |
| `cmd/mockprovider` | A predictable fake provider: fixed delay, chosen failures, and a log of what it received |

**May depend on:** Redis, the embedder, the `cache` schema, the control plane's settings snapshot.
**Must not:** read the `control` schema, or make a caller wait for telemetry.

Module layout and interfaces: [architecture](../docs/architecture-v7.md#gateway-modules).

**Built so far**, in reading order. Each folder has its own README:

| Folder | Job |
|---|---|
| [internal/mockprovider](internal/mockprovider/README.md) | The mock provider. Read it first; it is the smallest program here |
| [internal/chat](internal/chat/README.md) | The shapes of requests, answers and errors, which all other parts of the gateway use |
| [internal/anthropic](internal/anthropic/README.md) | Translates between Anthropic's format and our shapes, in both directions |
| [internal/responses](internal/responses/README.md) | Translates between OpenAI's newer format and our shapes, for callers |
| [internal/tasks](internal/tasks/README.md) | Reads the questions and answers of models that do not chat |
| [internal/providers](internal/providers/README.md) | Sends a request to a provider, and hides how providers differ |
| [internal/resilience](internal/resilience/README.md) | What to do after a failure, and the circuit breaker |
| [internal/routing](internal/routing/README.md) | Which models can answer a request, and in what order |
| [internal/config](internal/config/README.md) | The settings in memory: models, routes, teams and keys |
| [internal/sealed](internal/sealed/README.md) | Protects the copies of the settings outside our memory |
| [internal/shared](internal/shared/README.md) | What gateways hear through Redis: new settings, broken models |
| [internal/auth](internal/auth/README.md) | Who is calling, and whether they may |
| [internal/overload](internal/overload/README.md) | Says no at once when there is too much work |
| [internal/guardrails](internal/guardrails/README.md) | Personal data, blocked topics, and answers that must follow a JSON schema |
| [internal/cache](internal/cache/README.md) | Answers that are kept for the next one who asks the same |
| [internal/prompts](internal/prompts/README.md) | Puts a saved prompt in front of a request that names one |
| [internal/limits](internal/limits/README.md) | Requests per minute and budgets, counted in Redis by all gateways together |
| [internal/journal](internal/journal/README.md) | A copy of all usage on our own disk, in case Redis loses it |
| [internal/records](internal/records/README.md) | The shape of what a request leaves behind, for the gateway and the ingester |
| [internal/telemetry](internal/telemetry/README.md) | Sends what happened to each request on its way, without making it wait |
| [internal/ingester](internal/ingester/README.md) | A program of its own: brings what requests leave behind from Redis into the databases |
| [internal/pipeline](internal/pipeline/README.md) | The steps of one request. Here all parts above come together |
| [internal/tools](internal/tools/README.md) | The gateway for tools: what callers see, and how we reach servers with tools |
| [internal/api](internal/api/README.md) | The addresses, headers and bytes that callers see |
| [internal/memoryguard](internal/memoryguard/README.md) | For tests only: ends one that uses too much memory |
| [internal/startup](internal/startup/README.md) | Reads the settings, connects the parts, stops them in order |

## Rules for the code here

- Use the standard library first: `net/http`, `log/slog`, `encoding/json/v2`, `testing`. A new dependency needs a reason in the commit.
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
