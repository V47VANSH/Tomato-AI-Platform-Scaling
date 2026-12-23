# 0035. A gateway accepts only as many requests as stay fast

- **Version:** 1
- **Status:** Accepted

## Context

A gateway on 2 cores can hold 2,000 answers open at once, but then each of them is late. We had to choose the number after which it says "come back in a second" (503 with `Retry-After`).

The [load tests](../../tests/load/README.md) showed something worse than being late. Without a limit, 2,000 streams left the gateway so busy that it needed more than two seconds to connect to a provider. It
took that for the provider's fault, declared both healthy models broken, and refused everybody. It also tells the other gateways when a model is broken, so they would have stopped using it as well.

## Decision

| Limit for each gateway of 2 cores | Requests at once | Why |
|---|---|---|
| All together | 500 | Half of what fills its cores. The delay for 95 of 100 callers stays below 50 ms |
| One team | 300 | One team cannot take all the places |
| One model | 400 | A slow model cannot take all the places |

- It says no at once and never lets requests queue.
- It keeps up to 512 free connections to each provider, so that all accepted requests can use an open one. With 256, the same overload was answered about half as fast.
- The three numbers are settings (`GATEWAY_REQUESTS`, `GATEWAY_REQUESTS_PER_TEAM`, `GATEWAY_REQUESTS_PER_MODEL`). Measure again before changing them for a larger machine.

## Alternatives considered

- **No limit.** Serves more callers on paper. Overload would then look like an outage of the providers, on every gateway.
- **A limit of 1,000.** More places, but the cores are almost full and the delay is above 100 ms.
- **A queue.** Hides short peaks. In long ones everybody waits, and many leave before their turn while we still pay for their answer.
- **A limit that follows the measured delay.** Fits every machine by itself, but is much harder to explain and to test. Worth another look when machines differ in size.

## Consequences

- More callers than two gateways accept need a third gateway. This is a change of configuration and not of code.
- A single team that sends more than 600 requests at once to two gateways gets refusals even when the rest is free.
- The breaker still cannot tell a busy gateway from a broken provider. The limit makes sure that the question does not come up, so it must not be raised without a load test.
