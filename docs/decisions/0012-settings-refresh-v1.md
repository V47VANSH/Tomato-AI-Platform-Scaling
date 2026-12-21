# 0012. Settings snapshot in memory, refreshed by message and by timer

- **Version:** 1
- **Status:** Accepted

## Context

The gateway needs keys, budgets, routes and prompts on every request. The evaluators create a team and use its key immediately.

## Decision

The gateway holds the full snapshot in memory. A Redis message triggers a refresh, and a 10-second version check covers missed messages. An unknown key is looked up once in the control plane before it is refused; unknown keys are remembered for a few seconds. After each change the control plane also stores the snapshot in Redis, with credentials encrypted, so a new gateway can start while the control plane is down. Each gateway keeps its last good snapshot on disk too, encrypted, for the case where both are down.

If the lookup of an unknown key **fails**, the answer is 503, not 401. In February 2026 [OpenRouter told valid customers that their keys were wrong](https://openrouter.ai/blog/announcements/openrouter-outages-on-february-17-and-19-2026/) when its key cache failed. Lookups are also limited in number at once, so a burst cannot overload the control plane.

## Alternatives considered

- **Read Postgres on each request.** Always current, but it puts the database on the hot path and ties live traffic to it.
- **Timer only.** A new key could fail for up to 10 seconds, which would fail an automated test.

## Consequences

- The gateway keeps serving if the control plane is down.
- A revoked key can work for up to 10 seconds if the message is lost. Normally it stops within a second.
