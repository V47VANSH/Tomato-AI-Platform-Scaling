# 0019. Keep serving, within strict limits, when Redis is down

- **Version:** 1
- **Status:** Accepted

## Context

Redis holds budgets and rate limits. The first design refused every request when Redis was unreachable. That would repeat the
three-hour outage this platform exists to prevent, only with Redis as the cause.

## Decision

When Redis does not answer, each gateway switches to **degraded mode**:

- It keeps serving teams that were under budget at the last contact. Teams already over budget stay refused.
- Rate limits are counted in memory, with each gateway taking an equal share of the limit.
- Each team may spend a small allowance per gateway: 1% of its budget by default. After that it gets 503.
- Usage records are kept in the gateway's [journal](0022-usage-journal-v1.md) and sent when Redis returns. Traces are dropped and counted.
- Degraded mode ends when Redis answers, or after 15 minutes, when requests are refused.

Two Redis roles are configured separately: limits with usage, and the trace queue. They may be one server while small. A full trace
queue can then never push out budget counters.

## Alternatives considered

- **Refuse everything.** Exact budgets, but a complete outage.
- **Allow everything.** No outage, but no protection from an unlimited bill.
- **Count in memory always and correct later.** [TrueFoundry's documentation](https://www.truefoundry.com/docs/platform/gateway-plane-architecture) describes checks in memory with totals refreshed asynchronously. It has no Redis call per request, but parallel requests can pass a budget before the totals catch up. We use this idea only as the fallback.

## Consequences

- The most a team can overspend during an outage is known: allowance times number of gateways.
- The gateway needs a small permanent disk, or accepts losing unsent usage if it crashes during a Redis outage.
- This path rarely runs, so a test stops Redis under load on every release.
