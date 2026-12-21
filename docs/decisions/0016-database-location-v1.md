# 0016. Keep our own Postgres; Supabase remains an option for deployment

- **Version:** 1
- **Status:** Accepted

## Context

Supabase is Postgres, so the question is where the database runs, not which database it is. We depend on Postgres because:

- budgets, keys, prompts and grants are related records that must change together (transactions and foreign keys);
- spend and p95 reports are SQL aggregations and joins;
- pgvector keeps vectors beside the team and expiry they are filtered by;
- the same tables serve as a safe job queue (`SKIP LOCKED`).

The semantic cache is read while a caller waits, so its distance from the gateway matters.

## Decision

- Development uses the local Postgres container.
- For deployment, the default is Postgres beside the gateway on the backend host.
- If the chosen host has no permanent disk, `control`, `audit`, `billing`, `telemetry`, `knowledge`, `agents` and `demo` move to Supabase by changing the connection address. The `cache` schema stays beside the gateway; losing it is harmless.
- Our tables are never placed in Supabase's `public` schema, which its automatic web API exposes.

## Alternatives considered

- **Everything on Supabase from today.** Opening a connection from the development PC to Mumbai took about 40 to 60 ms when we measured it, and to Singapore 75 to 85 ms. The whole cache step is allowed 60 ms and the total overhead target is 50 ms. This cost nearly disappears only if gateway and database share a region.
- **Firestore.** No joins or SQL aggregation, so budgets and reports would need to be redesigned.

## Consequences

- The [free Supabase database](https://supabase.com/pricing) has 500 MB of storage and [up to 0.5 GB of memory](https://supabase.com/docs/guides/platform/compute-and-disk). Traces would need a retention limit there.
- Its direct address uses IPv6. On an IPv4-only host we would use the [session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres).
- With our own Postgres, backups are our job.
