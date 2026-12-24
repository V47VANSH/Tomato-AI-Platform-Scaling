# telemetry

Sends the trace of each request to Redis, where the ingester picks it up.

| File | Job |
|---|---|
| `queue.go` | Collects traces, and sends them together five times a second |

## Worth knowing

- **No request ever waits for a trace.** `Add` puts it into a list in memory and returns.
- **Too many are dropped, and counted.** Our memory holds 16 MB of them, and Redis the last 5,000. The log says how many were lost, at most once in a minute.
- **Nothing is sent twice.** If Redis does not answer, these traces are lost. What a request cost goes [another way](../limits/README.md), where nothing may be lost.
- **`go queue.send()` starts a goroutine**: a function that runs beside the others and costs a few KB. `Close` waits until it has sent the rest.
