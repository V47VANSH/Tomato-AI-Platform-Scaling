# Testing

## How we choose and check tests

1. **Follow the data.** For each value that matters, list where it is set and where it is used, and test every way between them:
   [data flows](data-flow.md).
2. **Go to the edges.** For each rule: just below, exactly at and just above the limit; empty, missing and wrong. Where a rule must hold for
   everything, a tool invents hundreds of values.
3. **Break the code.** [Mutation tests](mutation/README.md) make small mistakes on purpose. A mistake that no test notices is a gap. This is our
   measure of good tests, because coverage only says that a line ran.
4. **Measure the limits.** [Load tests](load/README.md) push one part at a time until something runs out, and log what it was.

Unit and integration tests are separate, in folders and in commands:

| | Unit | Integration |
|---|---|---|
| Tests | One rule alone | Several parts together, with real databases, networks and processes |
| Python | `tests/unit/` of each package, `uv run pytest -m unit` | `tests/integration/`, `uv run pytest -m integration` |
| Go | Beside the code, `go test ./internal/...` | `gateway/tests/`, `go test ./tests/...` |
| Takes | Seconds | Up to a minute |
| Kept apart by | A Python unit test that opens a connection fails | |

## Folders here

| Folder | Contents |
|---|---|
| `contract/` | The brief's contract, run with the official OpenAI SDK against any address |
| `chaos/` | Provider and service failures |
| `privacy/` | Searches everything the platform keeps for personal data |
| `support/` | Conversations with the refund agent, with real models |
| `load/` | How much each part can do, and what runs out first |
| `kubernetes/` | Gateways that come and go by themselves in a real cluster |
| `mutation/` | Breaks the code on purpose, to test the tests |
| `deploy/` | The program that brings a commit to the server, with a pretend Docker |
| `results/` | The complete output of the newest run of each kind |
| `datasets/` | PII, cache-pair and refund correctness sets |

Unit and integration tests stay with the code they test. Folders appear with their first test.

## Levels

The test levels answer different questions. A lower level never replaces a higher one.

| Level | Question | Uses | Where |
|---|---|---|---|
| Unit | Is this rule right? | Nothing external; a fake clock where time matters | Beside the code |
| Adapter | Do we translate each provider correctly? | Recorded real responses | `gateway/internal/providers/testdata` |
| Integration | Do our services work together? | Real Postgres and Redis, mock provider | `platform/*/*/tests/integration`, `gateway/tests` |
| Mutation | Would our tests notice a mistake? | A copy of the code, broken on purpose | `tests/mutation` |
| Contract | Would the evaluators' tests pass? | A running deployment and the official OpenAI SDK | `tests/contract` |
| Topics | How well are blocked topics found: by words, or by a small model? | A measurement, run by hand | [`tests/topics`](topics/README.md) |
| Chaos | Does it survive failure? | Mock provider told to fail, services stopped | `tests/chaos` |
| Privacy | Is a customer's personal data, or a password of an employee, anywhere afterwards? | The local platform: its disks, its logs and what the mock provider received | [`tests/privacy`](privacy/README.md), `portal/e2e/secrets.spec.ts` |
| Conversations | Does the refund agent understand people, and stay with its rules? | Real models, run by hand | [`tests/support`](support/README.md) |
| Load | Is it fast enough? | k6 and a mock provider with fixed delay | `tests/load` |
| Growing | Are gateways added and taken away without a lost answer or a wrong limit? | A Kubernetes cluster on one computer, k6 | [`tests/kubernetes`](kubernetes/README.md) |
| Permissions | Can anyone reach what is not theirs? | Generated from the list of roles and actions | `platform/services/*/tests` |
| Browser | Do the main console tasks work? | Playwright | `portal/e2e` |

The contract tests take the address as a parameter, so the same tests run locally and against the live links.

## Rules tested to the edge

| Rule | Cases that must exist |
|---|---|
| Circuit breaker | Opens on the exact failure count; only the allowed trial requests pass; wait doubles and is capped; no race under parallel calls |
| Fallback | 429, 500, 503, timeout, connection refused, every provider failing, failure after the first token |
| Budget | 50 parallel requests; crash between reserve and settle; repeated settlement; cost below one paisa |
| Rate limit | Exactly N, N+1, and across a minute boundary |
| Streaming | Tool-call arguments in pieces; usage in the last chunk; caller disconnects; placeholder split over two chunks |
| Several gateways | N+1 requests spread over two copies; one budget spent through both; a breaker opened by one is respected by the other |
| Settings | Control plane and Redis both down at start; a valid new key while the lookup fails gives 503, never 401 |
| Usage journal | Redis wiped before the ingester reads; gateway crash between reserve and settle; the same record twice |
| Redis outage | Under-budget team continues; over-budget team stays refused; allowance ends; saved usage arrives exactly once |
| Permissions | Every role against every action; a custom role gaining a permission its maker lacks; a `platform.` permission outside the Platform team; every team-owned record from another team; approving one's own request; removing the last admin |
| Customers | A customer pass refused by the console, control plane and gateway; an employee login refused as a customer; chat limits |
| Access checks | Revoked key, demoted person and expired pass, with the message delivered and with it lost; a forged pass; an agent doing what the person it acts for may not |
| Audit | Change without its record is impossible; edited, deleted and newest-removed rows are detected; a service cannot write the table directly, sign as another service or record another service's kind of action |
| Teams apart | For every team table found in the database: another team, no team, and a reused connection all return nothing; a child row pointing to another team is refused; no service user can skip the rules; the Platform user cannot read message text |
| Report key | Refused for LLM requests, other tools and agents; shows one team, or all for the Platform team; stops after expiry, a lost role or leaving |
| Test hooks | Off gives the same 404 as an unknown address; the chosen `rpm` and budget apply exactly; creation limits and the shared allowance hold; the key reaches nothing but LLM requests; a false forwarding header changes nothing |
| Agent limits | Another customer's order; a tool not granted; changed arguments after approval; several refunds just under the limit, per order, customer and agent; above the ceiling; instructions hidden in a document |
| PII | +91, spaces, dashes, 12 digits with valid and invalid checksum, PAN in lower case, Devanagari digits, order numbers that must not match |
| Schema repair | Valid first time, valid after repair, invalid twice, streamed request |
| Cache | Paraphrase hits; different id, amount, date or negation misses; other team misses; other end user misses; personal route never cached; expired entry misses |

## Correctness sets

Small reviewed files that grow whenever a mistake is found: `pii.jsonl`, `cache_pairs.jsonl` (same meaning and near
miss) and `refund_scenarios.jsonl`. They live in `tests/datasets`.

## Load test method

**Each part alone, first.** Every service has a test that raises the load step by step, with fixed limits for CPU and memory, until something runs out. The method and
what we learned: [load tests](load/README.md). A new service gets its test in the stage that builds it.

**Then the whole.** Three runs, because one number proves little:

1. **50 streams, 1 minute.** The brief's requirement.
2. **500 streams, two gateways.** Above our estimated launch peak of 333, to find what gives way first. The 10 times case of 3,333 streams needs larger
   machines and is run before we claim it. If the PC runs out before the gateway does, the
   report says so.
3. **50 streams while Redis, Postgres and one gateway are stopped in turn.** Shows the failure table is true: [chaos tests](chaos/README.md).

Rules for all of them:

- 50 streams open at once, for long enough to collect a stable p95.
- The mock provider waits a fixed, known time, so no free quota is used and provider time is known.
- **Overhead = total time minus time waiting for the provider.** The gateway reports both in a `Server-Timing` header, and
  the test checks the result against the mock's known delay.
- Results record the machine, commit and settings. A number without those is not published.

## Real providers

Free quotas are small, so real calls are kept to a short smoke test, run by hand and before each release: one plain, one
streamed and one tool call per provider. Responses worth keeping are recorded as adapter fixtures, with keys removed.

## Reports

Complete runs are kept, also the ones that went badly, with the command and the commit: [test results](results/README.md) and [load runs](load/runs/README.md).
Only trials and partial runs are not committed.
