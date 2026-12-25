# ingester

Moves what the gateways leave behind from Redis into the databases. It is a program of its own (`cmd/ingester`), and no request waits for it.

```
usage   ->  Redis  ->  up to 500 at once  ->  the ledger, in the main database    ->  removed from Redis
traces  ->  Redis  ->  up to 100 at once  ->  the telemetry database              ->  removed from Redis
a gateway's journal, five minutes later, over HTTP  ->  the ledger, if something is missing
```

| File, in reading order | Job |
|---|---|
| `run.go` | Connects the parts and stops them. **Start here** |
| `mover.go` | Takes records out of one line in Redis, and only removes them when the database has them |
| `database.go` | The few functions that we may call in Postgres |
| `keeper.go` | Prepares the tables for the next days, and fills the counters of the budgets and limits if Redis has lost them |
| `door.go` | Its addresses: `/health`, `/ready`, and the one for the journals |
| `forwarder.go` | Sends a copy of the traces to another system for monitoring, if there is one |
| `settings.go` | What can be chosen at the start |

## Worth knowing

- **A record can come twice and is never lost.** Whoever removes it before it is stored can lose it; whoever does it afterwards can crash in between. So it is stored first, and the database counts each record once.
- **Redis gives each record to one ingester.** If that one crashes, another takes over after a minute.
- **A wrong record is put aside** into `tomato:stream:refused`, with an error in the log. Otherwise all others would wait behind it for ever. It is found by trying the records one by one.
- **Everything else is tried again** without end. Meanwhile the records wait in Redis.
- **It cannot change or delete anything** in the databases, only add ([decision](../../../docs/decisions/0038-records-enter-through-functions-v1.md)).
- What happens when Redis has lost something: [decision](../../../docs/decisions/0039-what-happens-after-lost-records-v1.md).

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `INGESTER_DATABASE_URL`, `INGESTER_TELEMETRY_DATABASE_URL` | none, must be set | The two databases, as the user `ingester` |
| `TOMATO_JOURNAL_TOKEN` | none, must be set | Shows that a gateway is asking. The gateways need the same one |
| `REDIS_LIMITS_URL`, `REDIS_QUEUE_URL` | `redis://127.0.0.1:6380/0` and `/1` | Where usage and traces wait |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS` | none | Another system for monitoring that takes OTLP over HTTP as JSON, and its key: `name=value,name=value`. It gets numbers and names of models, no texts and no persons. What it does not take in time is left out |
| `INGESTER_ADDRESS` | `127.0.0.1:8091` | Its own addresses. Never published |
