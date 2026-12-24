# limits

Decides whether a team may send one more request, and counts what it used.

```
Admit: "this will cost about ₹3"  ->  reserved ₹3   ->  the provider answers  ->  Settle: "it was ₹1"  ->  spent ₹1, reserved ₹0
```

| File, in reading order | Job |
|---|---|
| `money.go` | Amounts, and the price of a request |
| `limits.go` | `Admit` and `Settle`. **Start here** |
| `counters.go` | Which counters a request belongs to: the day, the month, all time, and for test teams the shared allowance |
| `admit.lua` | Runs inside Redis: check the limits and reserve |
| `settle.lua` | Runs inside Redis: replace the reservation by the real cost, and hand the usage record on |

## Worth knowing

- **All gateways count together**, so the numbers are in Redis and not in our memory.
- **A script is one step.** Between its lines nobody else can change anything, so two requests can never both take the last place.
- **A budget can be passed by the requests that were admitted before it was full**, by what they cost more than their estimate. Never by more requests.
- **Both scripts can be repeated.** The Redis client does so by itself when a connection breaks.
- **An error is not a refusal.** It means that Redis did not answer.
- **Money is a whole number** of micro-rupees. ₹1 is 1,000,000.

## What is in Redis

| Key | Holds | Ends |
|---|---|---|
| `tomato:rl:{team}:<key>` | The requests of an API key in the last 60 seconds | after 61 s |
| `tomato:bud:{team}:2026-12-24`, `:2026-12`, `:total` | Spent and reserved, in money and tokens | a day after the period; `total` never |
| `tomato:bud:test-teams:2026-12-24` | The same for all test teams together | a day after the period |
| `tomato:resv:{team}` | The open reservations, by the time at which they end | when none is open |
| `tomato:resv:{team}:<request>` | One of them | when it is settled, or 5 minutes later at the team's next request |
| `tomato:resv:{team}:<request>:settled` | The sign that it was paid | after an hour |
| `tomato:stream:usage` | Usage records for the ledger | when the ingester has stored them |

Why reservations: [ADR 0006](../../../docs/decisions/0006-money-and-budgets-v1.md). Try a mistake in the scripts: `python tests/mutation/run.py lua`.
