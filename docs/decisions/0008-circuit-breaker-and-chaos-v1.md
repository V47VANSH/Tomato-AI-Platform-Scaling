# 0008. Breaker per model in memory, separate breaker for chaos

- **Version:** 1
- **Status:** Accepted

## Context

One bad model must not close a whole provider. The chaos header is available to any caller, so it must not be a way to break other teams.

## Decision

One breaker per provider model, kept in each gateway's memory. When one gateway opens a breaker it tells the others through Redis, and they open theirs for the same period. Each gateway still decides alone if that message never arrives. Failures caused by the chaos header feed a separate breaker for that API key only.

## Alternatives considered

- **Shared state read from Redis on each request.** Slightly more consistent, but it adds work to every request and stops working when Redis does.
- **Chaos failures on the real breaker.** Easy to show, but one tester could take a provider away from all 40 teams.

## Consequences

- With several gateways, one discovery protects all of them within moments. Without Redis, each needs about five failures.
- Restarting a gateway resets its breakers. It relearns quickly.
- Evaluators see their key's breaker open. The trace marks those attempts as chaos.
