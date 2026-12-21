# 0023. Traces in their own database, money beside teams and keys

- **Version:** 1
- **Status:** Accepted

## Context

All schemas shared one Postgres, and the ledger sat next to the traces. In October 2026 another gateway company
[reported a 48-minute outage](https://llmgateway.io/blog/incident-report-october-19-2026): slow log queries from a dashboard held a
lock that blocked a schema change, and requests needing that table failed. Our design allowed the same.

## Decision

- `telemetry` moves to its own database, with its own connection address and users.
- The ledger and its hourly summary move to a new `billing` schema in the main database, beside teams, keys and prices.
- No query joins the two. The control plane looks up names for the ids it finds in traces.
- Dashboard queries have a time limit. Schema changes give up after a few seconds of waiting for a lock and are retried.
- Trace storage sits behind one interface in the ingester and one in the control plane.

## Alternatives considered

- **Separate schemas only.** Tidy, but locks, memory and disk are still shared.
- **ClickHouse now.** [Langfuse moved to it](https://langfuse.com/blog/2024-12-langfuse-v3-infrastructure-evolution) at tens of thousands of events a minute. We are far below that at launch.

## Consequences

- One Postgres server can hold both databases at first, which separates locks but not CPU or disk. A real client gets two servers.
- If traces are down, budgets, keys and money are unaffected.
