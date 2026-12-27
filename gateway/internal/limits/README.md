# limits

Decides whether a team may send one more request, and counts what it used.

```
Admit: "this will cost about ₹3"  ->  reserved ₹3   ->  the provider answers  ->  Settle: "it was ₹1"  ->  spent ₹1, reserved ₹0
```

| File, in reading order | Job |
|---|---|
| `money.go` | Amounts, and the price of a request |
| `limits.go` | `Admit` and `Settle`. **Start here** |
| `counters.go` | Which counters a request belongs to: the budgets of its team, the [limits](../../../docs/decisions/0052-limits-and-alerts-v1.md) that count for it, and for test teams the shared allowance |
| `admit.lua` | Runs inside Redis: check the limits and reserve |
| `settle.lua` | Runs inside Redis: replace the reservation by the real cost, hand the usage record on, and say so when 75, 90, 95 or 100% are reached |
| `keeper.go` | What the gateway really asks. It uses the rows above, notices when Redis is away, and hands in later what Redis has missed |
| `outage.go` | What one gateway allows by itself during that time |
| `refill.go` | Fills the counters from the ledger when Redis is empty. The [ingester](../ingester/README.md) calls it |

## Worth knowing

- **All gateways count together**, so the numbers are in Redis and not in our memory.
- **A script is one step.** Between its lines nobody else can change anything, so two requests can never both take the last place.
- **A budget can be passed by the requests that were admitted before it was full**, by what they cost more than their estimate. Never by more requests.
- **Both scripts can be repeated.** The Redis client does so by itself when a connection breaks.
- **An error is not a refusal.** It means that Redis did not answer.
- **Money is a whole number** of micro-rupees. ₹1 is 1,000,000.
- **Comparisons get the first 80 percent of each limit** (`Ask.CanWait`), so live requests always find the rest ([decision](../../../docs/decisions/0066-evaluations-v1.md)).

- **A limit about a model or a provider account gets an admission of its own** for each model that is tried (`Ask.IsPart`). It counts only in that limit, so nothing is counted twice.

## When Redis is away

```
Redis answers: count there  ->  it is away: count alone  ->  every second: is it back?  ->  hand in what it missed, count there again
```

**Late is not away.** A gateway with too much to do gets a good answer too late. So a request asks up to five times, for 100 ms each. Redis is away if nobody got an answer in that time, or if it says clearly that it cannot count.

| For each gateway alone | Limit |
|---|---|
| Requests per minute | Its share: with two gateways half of the key's limit, but at least one |
| A limit for a minute | Its share, in the same way |
| A budget, and every other limit | A hundredth of it. A budget that was empty before stays empty |
| Time | 15 minutes. After that nobody can say what the teams have spent, and callers get a 503 |

Why: [ADR 0019](../../../docs/decisions/0019-redis-outage-v1.md).

**A Redis that has lost everything** counts as away, until the counters are filled again. Otherwise every budget would begin at zero ([ADR 0039](../../../docs/decisions/0039-what-happens-after-lost-records-v1.md)).

## What is in Redis

| Key | Holds | Ends |
|---|---|---|
| `tomato:rl:{team}:<key>` | The requests of an API key in the last 60 seconds | after 61 s |
| `tomato:bud:{team}:2026-12-24`, `:2026-12`, `:total` | Spent and reserved, in money and tokens | a day after the period; `total` never |
| `tomato:bud:test-teams:2026-12-24` | The same for all test teams together | a day after the period |
| `tomato:resv:{team}` | The open reservations, by the time at which they end | when none is open |
| `tomato:resv:{team}:<request>` | One of them | when it is settled, or 5 minutes later at the team's next request |
| `tomato:resv:{team}:<request>:settled` | The sign that it was paid | after an hour |
| `tomato:limits:ready` | The sign that the counters are right | never |
| `tomato:limits:check` | Nothing. Whoever can write it knows that Redis takes something again | after a minute |
| `tomato:stream:usage` | Usage records for the ledger | when the ingester has stored them |

**How much memory:** about 240 bytes for each request, for an hour. The 256 MB on a laptop are enough for about 290 requests a second for a whole hour, and 1 GB for about 1,100.

Why reservations: [ADR 0006](../../../docs/decisions/0006-money-and-budgets-v1.md). Try a mistake in the scripts: `python tests/mutation/run.py lua`.
