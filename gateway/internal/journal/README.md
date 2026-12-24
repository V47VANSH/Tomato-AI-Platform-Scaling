# journal

Writes down on the gateway's own disk what each request reserved and what it used. Redis has the same, but can lose what it has just confirmed.

```
{"event":"reserved","request_id":"r1","usage":{… the estimate …}}
{"event":"settled","request_id":"r1","usage":{… what was used …}}
```

| File | Job |
|---|---|
| `entry.go` | What one line says |
| `journal.go` | Collects lines and brings them to the disk. **Start here** |
| `handover.go` | Compares old files with the ledger, and deletes them |
| `ledger_client.go` | Reaches the ledger through the ingester |

## Worth knowing

- **`Add` never waits.** It puts the line into memory, and a goroutine beside the requests writes five times a second.
- **"Reserved" without "settled"** means that the gateway crashed in between. The ledger then gets the estimate.
- **A line may be there twice**, after a failure of the disk. The ledger takes each request only once.
- **It contains no questions, answers or personal data**, only ids, tokens and money.
- **A file is deleted when the ledger has everything in it.** That is checked when it has rested for five minutes. If the ledger learns something new from it, Redis has lost records, and the log says so.

Why: [ADR 0022](../../../docs/decisions/0022-usage-journal-v1.md) and [ADR 0039](../../../docs/decisions/0039-what-happens-after-lost-records-v1.md).
