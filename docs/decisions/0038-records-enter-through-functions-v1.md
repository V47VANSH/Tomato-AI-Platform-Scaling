# 0038. Usage and traces enter the database only through functions

- **Version:** 1
- **Status:** Accepted

## Context

Redis delivers a record at least once, so the same one can come twice. [0021](0021-telemetry-at-scale-v1.md) says that a summary may then count it only once. That needs one step which adds the rows, sees which of them were new, and counts
only those. Whoever writes that step also needs the right to change the summary, and with an ordinary right to change a table, a mistake could also change what is there.

## Decision

- `billing.add_usage(records)` and `telemetry.add_traces(records)` take a list of records in the form of their [contract](../../contracts/README.md), and do all of it in one step. They return how many were new.
- The ingester may call them, and has no right to any table. So it can add, and never change or delete. The [audit log](0026-logging-and-tracking-v1.md) works the same way.
- The functions belong to a user that nobody can log in as.
- They also create the part of a table for a month or a day if it is missing. Usually it is there, because the ingester asks for the next ones every hour.
- The hours and months of the ledger are those of India, because budgets are.

## Alternatives considered

- **The ingester writes the tables itself.** The usual way. The rule "count only new rows" would be in Go and could be tested only together with a database, and the ingester would need the right to change sums.
- **Triggers on the tables.** Nobody could forget the summary. But a trigger runs for each row, and it is hard to see that a table changes another one.
- **Work out the summary again every minute.** No counting twice, but the same rows are read again and again.

## Consequences

- One statement for up to 500 records. No trip between the ingester and the database for each row.
- A new field in a record needs a migration as well. The contract would need a change anyway.
- Creating a part stops everybody who uses the table for a moment. If somebody holds the table for five seconds, the ingester gives up and tries again, and the records wait in Redis.
