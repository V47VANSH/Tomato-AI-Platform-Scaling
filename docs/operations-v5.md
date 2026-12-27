# Operations: targets, capacity, metrics and failure

**Version:** 5

## Targets

| Measure | Target |
|---|---|
| Gateway availability, not counting the case where every provider is down | 99.9% a month, about 43 minutes of downtime |
| Added delay | p95 under 50 ms at 50 streams, and still at 500 and at the estimated launch peak |
| Trace visible in the console | Within 10 seconds, p95 |
| Usage records lost | None while either Redis or the gateway's disk survives |
| Settings change in effect | Within 1 second normally, 10 at most |

These are goals. Business and quality numbers are under [metrics](#metrics). A target counts as met only when a published test result shows it.

## Capacity plan

**Every figure here is an estimate**, to be replaced by measurements. The brief gives only 40 teams, and 50 streams for its load
test, which is a test size and not a traffic forecast.

| Assumption | Value | Basis |
|---|---|---|
| Requests per team at peak | 25 a minute | Gives 17 a second for 40 teams. [Uber reported](https://www.uber.com/blog/genai-gateway/) a peak of 25 a second for close to 30 teams in 2024 |
| Length of one answer | 20 seconds | Our guess |
| Tokens per request | 3,500 | Our guess |
| Average load as a share of the peak | 30% | Our guess |
| Stored per request | 2 KB for the trace, 14 KB for its text | About 4 characters per token |

What follows from them:

| | Launch, 40 teams | 10 times, 400 teams |
|---|---|---|
| Requests a second at peak | 17 | 167 |
| Streams at once | 333 | 3,333 |
| Requests a day | 430,000 | 4.3 million |
| **Provider tokens a minute at peak** | **3.5 million** | **35 million** |
| Trace data a day, plus text | 0.9 + 6 GB | 9 + 60 GB |
| Kept: 90 days of traces, 7 days of text | about 120 GB | about 1.2 TB |
| Trace queue after an hour without the ingester | about 1 GB | about 10 GB |

The bold row decides the most. A free Groq model allows 8,000 tokens a minute, about 0.2% of the launch peak. **A real launch needs
paid provider accounts.** The free ones are enough to demonstrate and be tested, not to serve 40 teams.

### Size of each service

The sizes at the launch. Gateway, embedder, console, MCP gateway and databases were [measured](../tests/load/README.md), the others are still guesses. The sizes for 10 times the traffic are all guesses.

| Service | Launch | 10 times | Add a copy when |
|---|---|---|---|
| Gateway | 2 copies, 2 CPU, 1 GB | 7 copies of the same size: each accepts 500 answers at once | CPU above 60%. In [Kubernetes](../infra/kubernetes/README.md) this happens by itself |
| Embedder | 2 copies, 2 CPU, 1.5 GB. Its two models alone take 0.9 GB | 4 copies | p95 above 40 ms |
| Ingester | 1 copy, 1 CPU, 512 MB | 3 copies | Oldest waiting record above 30 seconds |
| Control plane | 2 copies, 0.5 CPU, 512 MB | 3 copies | CPU above 60% |
| Agent runtime | 2 copies, 1 CPU, 1 GB | 6 copies | Running agents above 70% of the limit |
| MCP gateway | 2 copies, 0.5 CPU, 512 MB. With 1 CPU it passes on 1,900 calls a second | 4 copies | Open calls above 70% of the limit |
| Eval runner | 1 copy, 0.5 CPU, 512 MB | 2 copies | Runs waiting longer than 5 minutes |
| Console | 1 copy, 1 CPU, 512 MB ([measured](../tests/load/README.md)) | 2 copies | CPU above 60% |
| Redis for limits | 1 GB with a replica | 4 GB with a replica | Memory above 60% |
| Redis for the trace queue | 2 GB | 12 GB | Memory above 60% |
| Main Postgres | 2 CPU, 8 GB, 50 GB disk, 200 connections, with a replica | 4 CPU, 16 GB, 200 GB | Disk or connections above 70% |
| Telemetry Postgres | 4 CPU, 16 GB, 250 GB disk | Replaced by ClickHouse and object storage | Disk above 70%, or dashboard p95 above 2 seconds |

**Connections to Postgres are shared by all services, so somebody has to add them up.** On one host they may open 131 together: 75 for a control plane, 10 for each gateway, 15 each for agents and
evaluations, 6 for the ingester. `scripts/check_databases.py` compares the sum with what Postgres gives. A second control plane brings 75 more: then raise the limit again, or put a pool such as PgBouncer in between.

## Metrics

Each audience asks a different question, so each has its own page in the console. **Every target marked "ours" is a starting guess.** They are
reset after 30 days of real data.

### Executive summary page

**Not built.** This is the plan for it. Today the console shows spend, budgets, errors and delay under "Analytics".

| Metric | Shown beside it, because one alone misleads |
|---|---|
| Net value this quarter in ₹: proven benefit minus everything the AI cost | The assumption behind the benefit, and who entered it |
| Spend against budget | Month-end forecast |
| Cost per resolved case, AI | The same for a person. AI cost includes handovers and wrong refunds |
| Resolution rate | Customer satisfaction and repeat contact |
| Wrong refunds paid | Valid refunds refused |
| Availability | How much of the month's allowed downtime is left |
| Serious AI incidents, and money moved without authorisation | Target: zero |

"Value" needs a figure the platform cannot know: what a case costs when a person handles it. Until someone enters it with a source, the
page shows cost only and says why.

### By audience

| Audience | Metric | Calculation | Target | Basis |
|---|---|---|---|---|
| Finance | Spend with a known owner | ₹ tagged with team, application and environment ÷ total ₹ | 98% | Ours |
| Finance | Bill accuracy | Gap between ledger and provider invoice ÷ invoice | 1% or less | Ours |
| Finance | Forecast error | Gap between forecast and actual ÷ actual | 15%, then 10% | Ours |
| Platform engineers | Availability | Good requests ÷ valid requests, without callers' own mistakes | 99.9% | [OpenAI's paid tier](https://openai.com/api-scale-tier) promises 99.9% |
| Platform engineers | Added delay, p95 | Total time minus provider time | Under 50 ms | The brief |
| Platform engineers | Time to first token, p95 | First token sent minus request received | Under 2 s | Ours |
| Platform engineers | Fallback success | Requests saved ÷ fallbacks tried | 95% | Ours |
| Platform engineers | Quota left | Per provider and model, now | Above 20% | Ours |
| Product teams | Task success | Passing answers ÷ sampled live answers | No drop from the last version | Ours |
| Product teams | Judge agreement | AI judge matches a person ÷ cases scored by both | 85% | Ours; [Zepto reports](https://databricks.com/blog/evaluation-first-ai-agents-how-zepto-scales-customer-support-databricks-and-mlflow) 80 to 90% |
| Product teams | Wrong cache answers | Wrong hits ÷ hits checked | Under 1% | Ours |
| Security | Personal data caught | Items masked ÷ items present, per type, on a test set | 99% for phone, PAN and Aadhaar | Ours |
| Security | Complete audit records | Sensitive actions fully logged ÷ all | 100% | Ours |
| Support | True resolution | Closed with no person and no repeat contact in 7 days ÷ all conversations | 40%, then 55% | Ours |
| Support | Refunds against policy | ₹ against policy ÷ ₹ refunded, from a checked sample | No worse than people | Ours |

The brief also asks for p50 and p95 delay, error rate, spend by team and cache hit rate. Those are on the Overview page.

### Numbers we show with care or not at all

- **Average delay** hides the slowest customers. We show p50, p95 and p99.
- **Total tokens** rewards waste. It appears only next to cost and results.
- **Resolution rate alone** counts customers who gave up. It always appears with repeat contact.
- **"Work of N employees"** is not calculated.

### Metric rules

- One definition per metric, in this file. The console shows it when you point at the number.
- Money comes only from the ledger, never from traces.
- A metric measured on a sample shows the sample size.
- Teams see their own costs for a period before anyone is charged for them.
- Trace fields use the [OpenTelemetry names for AI calls](https://github.com/open-telemetry/semantic-conventions-genai) when exported. Those names are still marked as in development, so the
  translation is in one file.

## What is monitored

| Area | Signals | Alert when |
|---|---|---|
| Gateway | Requests, errors, added delay, open streams, refusals | Errors use up 2% of the month's allowance in 1 hour, or 5% in 6 hours; added delay above 50 ms for 5 minutes |
| Providers | Failures, breaker state, quota used, first-token time | A breaker open for 5 minutes; quota above 80%. The page shows what is left per provider |
| Queues | Length, age of the oldest record, dropped traces | Usage older than 60 seconds; any drop |
| Redis | Memory, connections, delay | Memory above 70%; degraded mode on |
| Postgres | Connections, disk, slow queries, partitions ready | Above 70%; fewer than 2 days of partitions |
| Every service | CPU, memory, restarts | Above 80%; a restart loop |
| Money | Spend against budget per team; journal against ledger | 80% and 100% of a budget; any record missing after 5 minutes |

The error alerts follow [Google's SRE workbook](https://sre.google/workbook/alerting-on-slos/): they wake someone when the allowance is being
spent quickly, not for every short burst of errors.

## When something fails

| What stops | Callers notice | What happens | Recovery |
|---|---|---|---|
| One provider | Slightly slower | Fallback; breaker opens | By itself |
| Every provider | 503 | Cached answers still work | By itself |
| One gateway copy | Its open streams break | The load balancer uses the others | New copy starts |
| Redis | Nothing for most teams | Degraded mode for up to 15 minutes | Stored usage is sent, then normal |
| Main Postgres | Nothing; the cache misses | Usage waits in Redis and the journal; the console cannot save | The ingester catches up |
| Telemetry database | Nothing | Traces wait in the queue; dashboards show no new data; budgets and keys work | The ingester catches up |
| Ingester | Nothing | The queue grows; old traces drop when it is full, usage does not | Catches up |
| Control plane | A key made seconds before may get 503 | Nothing can be created or changed; new gateways start from the copy in Redis, or on disk | By itself |
| Supabase | New sign-ins fail | Signed-in people continue until their token expires | By itself |
| Embedder | Searches in documents fail | The cache still finds questions in the same words, and no longer similar ones | By itself |
| Prometheus | Nothing | The health page says it has no data | By itself |

Before the first release, each row gets a test in `tests/chaos`. The Supabase one works by blocking its address.

## What breaks first at 10 times the traffic

The same as a picture, with the measurements behind it: [how it grows](scaling-v1.md#what-breaks-first).

1. **Provider quotas**, long before our code. Remedy: paid tiers, several accounts, provisioned capacity.
2. **Telemetry storage**, at about 70 GB a day. Remedy: object storage for text and ClickHouse for traces, behind the interface that already exists.
3. **Trace queue memory.** The launch size of 2 GB covers an ingester outage of about two hours at launch, but only 12 minutes at 10 times. Remedy: the larger queue in the table above, then Kafka.
4. **Embedder CPU.** Shows up as cache misses, not errors: 536 new questions a second kept its 2 CPUs three quarters busy, because each gateway sends it only one at a time. Remedy: more copies.
5. **Redis for limits.** At 167 requests a second it does little work, so this comes much later. Remedy: split by team.

## Deployment

| | First live version | For a real client |
|---|---|---|
| Layout | One host, Docker Compose, two gateway copies behind a proxy | Kubernetes, in at least two zones. [The files](../infra/kubernetes/README.md) are here, and [tested](../tests/kubernetes/README.md) in a cluster on one computer ([ADR 0074](decisions/0074-kubernetes-for-many-gateways-v1.md)) |
| Postgres and Redis | Containers on that host | Managed, with replicas and automatic failover |
| Keys and passwords | Environment on the host | A secret manager, with scheduled changes |
| Backups | None yet, because it holds example data. Before real teams use it: a daily dump, copied off the host | Continuous, restore to any minute, restore rehearsed every quarter |

**The first live version runs on one host, and that host is a single point of failure.** Two gateway copies there prove that limits stay correct
with several copies and that updates do not drop requests. They do not survive losing the machine. The 99.9% target applies to
the second column.

## Records and Indian privacy law

Traces are kept 90 days and request text 7. The audit log is kept without an end date, because India's data protection rules are
[reported to require](https://www.hlc.com/en/publications/indias-digital-personal-data-protection-act-2023-brought-into-force-) certain logs for at least a year and a detailed breach
report within 72 hours. This is not legal advice: a real client must confirm which logs are meant and the dates that apply.

## Releases

Images run as a normal user, are pinned to exact versions and are scanned in CI. A release goes out one gateway at a time and is
taken back by starting the previous image; migrations are written so the previous version still works.
