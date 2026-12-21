# 0003. Postgres and Redis only

- **Version:** 1
- **Status:** Accepted

## Context

We need relational data, vectors, traces, a queue, limits and a cache. The brief suggests Qdrant, ClickHouse and Kafka among the options. Everything must also run on one development PC.

## Decision

Postgres with pgvector stores settings, traces and vectors, with traces in a [separate database](0023-separate-telemetry-database-v1.md). Redis holds limits, budgets and the queue (Redis Streams).

## Alternatives considered

- **ClickHouse for traces.** Much better at billions of rows. Our launch estimate is about 430,000 requests a day.
- **Qdrant for vectors.** Not needed: the cache compares a small, already filtered set.
- **Kafka.** Stronger durability, heavy to run for one consumer.

## Consequences

- Two stateful systems to back up, host and explain.
- Production use needs a replica and automatic failover for both. See [operations](../operations-v1.md).
- Trace volume is the first thing to outgrow this. Only the ingester and the trace queries would change.
