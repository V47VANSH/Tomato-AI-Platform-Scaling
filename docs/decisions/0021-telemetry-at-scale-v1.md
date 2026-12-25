# 0021. Partitioned traces, separate bodies, ready-made summaries

- **Version:** 1
- **Status:** Accepted

## Context

The first design kept request text inside `traces` and let the dashboard calculate percentiles over raw rows. That works for a demo.
At the [estimated](../operations-v2.md#capacity-plan) 430,000 requests a day it already means about 7 GB a day and slow pages, and
ten times more at 10x.

## Decision

- `traces` and `trace_attempts` are partitioned by day, `usage_ledger` by month, from the first migration. Old data is removed by dropping a partition, which is instant.
- Request and response text goes to `trace_bodies`, limited to 16 KB per side and kept 7 days. The trace itself is kept 90 days, the usage ledger indefinitely.
- The ingester updates per-minute summaries in the same transaction as the rows, and only for rows that are new, so a repeated delivery is not counted twice.
- Percentiles come from counts in fixed latency ranges. Counts can be added across minutes and teams; percentiles cannot.

## Alternatives considered

- **Raw rows only.** Exact and simple, but slower every day.
- **ClickHouse now.** Probably needed at ten times our launch estimate, with a third stateful system to run. The ingester is the only writer, so it can be added later without touching the gateway.
- **Materialised views.** Recalculate everything on each refresh.

## Consequences

- Dashboard p50 and p95 are estimates within the width of a latency range, and the console says so. A single trace shows exact times.
- Partitions must exist before midnight. A daily job creates a week ahead, and an alert fires if fewer than two days remain.
