# 0022. Write usage to disk as well as Redis

- **Version:** 1
- **Status:** Accepted

## Context

A usage record lived only in Redis until the ingester stored it. Redis copies data to its replica a moment later, so
[a failover can lose writes it had already confirmed](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/).
We would then have spent money that no record shows.

## Decision

- Each gateway appends every reservation and every settlement to a journal file on its own disk, in batches, without making the caller wait.
- The ingester stores usage from Redis as before. A recovery job compares each gateway's journal with the ledger and adds what is missing. The ledger's key makes a second delivery harmless.
- A reservation without a settlement, for example after a crash, is recorded at its estimated cost and marked as an estimate.
- Journal files are deleted after the ledger holds everything in them.
- During a Redis outage ([0019](0019-redis-outage-v1.md)) the same journal is the only copy, so there is one mechanism and not two.

## Alternatives considered

- **Write to Postgres before each provider call.** Strongest, but it puts a database on the hot path.
- **Make Redis wait for its replica.** Reduces the risk without removing it, and slows every request.
- **Trust the provider's invoice.** Arrives late and does not know our teams. We still compare against it each month.

## Consequences

- Gateways need a small permanent disk.
- Usage is lost only if Redis loses it and that gateway's disk is lost too, or if the machine stops before the last batch reaches the disk.
