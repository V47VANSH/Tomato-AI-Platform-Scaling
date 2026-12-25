# Load tests: how much, and what runs out first

```
python tests/load/run.py                  everything, about 30 minutes
python tests/load/run.py settings console    only the tests with one of these words in their name
```

It starts a separate copy of the platform, sends more and more load to **one part at a time**, and removes the copy. Your local data is not touched.
Every part has a fixed limit of CPU and memory, the size planned for the launch. Once a second it logs the CPU and memory of every container, and what Postgres is waiting for.

| File | Job |
|---|---|
| `run.py` | The list of tests, and the steps of load. Start reading here |
| `resources.py` | Logs CPU, memory and waiting |
| `request.js` | One pretend caller, for [k6](https://k6.io) |
| `database/` | One small SQL file for each database test, for `pgbench` |
| `compose.yaml` | The limits |
| [`results.md`](results.md) | The newest numbers of every test |
| [`runs/`](runs/README.md) | Every complete run with all samples, and what was special about it |

## The gateway

**The promise: with 50 streams at once, 95 of 100 callers wait less than 50 ms longer than the provider needs. Measured for a minute, through the proxy and two gateways: 5.9 ms.** This still contains about 2.9 ms that the
mock provider itself is late, so our own part is smaller. Each of these requests was checked against limits and budgets, searched for personal data, written to a journal and recorded.

One gateway on 2 cores, without its limits:

| Callers at once | Answers a second | Delay p95, streamed | Delay p95, in one piece | CPU, streamed |
|---|---|---|---|---|
| 50 | 135 | 5 ms | 5 ms | 8% |
| 500 | 1,351 | 12 ms | 12 ms | 46% |
| 1,000 | 2,407 | 108 ms | 106 ms | 76% |
| 2,000 | 2,205 | 816 ms, and 16% refused | 857 ms, and 7% refused | 93% |

- **These numbers are from Ubuntu.** The run before, `ec6d862`, was made under Windows on the same PC, where Docker runs in a virtual machine: 500 streams waited 106 ms there, and at most 1,800 were answered in a second. The gateway has changed a little since, too, so
  this does not say how much each of the two did.
- **The CPU runs out first,** at about 2,400 streamed answers a second. We expect 17 a second at the launch.
- **Limits, guardrails and records cost about a fifth more CPU:** 1.27 ms for each streamed answer, and 1.05 without them, both measured on the same evening under Windows. On Ubuntu a streamed answer takes 0.68 ms.
- **Near that point everything queues.** With 500 streams the CPU is less than half busy, and half of the callers wait 3 ms. With 1,000 it is three quarters busy, and half of them wait 64 ms. Memory is no problem: 275 MiB with 2,000 streams.
- **So a gateway accepts 500 requests**, 300 of them from one team, and says "come back in a second" to the others. The three limits and their reasons: [ADR 0035](../../docs/decisions/0035-a-gateway-accepts-what-stays-fast-v1.md).
- **Collecting an answer costs less than streaming it.** The gateway always reads the provider's answer as a stream. For a caller who wants it in one piece it writes once instead of once for each word,
  and most of the work of a stream is Linux sending single words.
- **An overloaded gateway can take a healthy neighbour for a broken one,** because it reads the answers too late itself. Without limits this happened with a provider, and later with Redis. It is also where the refusals in this table come from: when 2,000
  callers arrive in the same instant, nobody gets an answer from Redis within half a second. The gateway then counts alone for some seconds, within a small allowance. The limits prevent that: with 1,000 callers on two gateways there are hardly more refusals than
  before Redis was asked at all (3,643 then, 4,003 now). [What went wrong, and how we found it](runs/README.md#an-outage-that-was-none).
- **New settings with 400 teams and 10,000 keys** come from the control plane about 120 times a second, in 19 ms. A gateway asks once for each change, so this is enough for dozens of gateways.
  Its copy on disk is 2.9 MB.

Through the proxy, to two gateways with their normal limits, all from one team:

| Callers at once | Answers a second | Refused at once | Delay p95 of the others | CPU of each gateway |
|---|---|---|---|---|
| 50 | 137 | none | 5 ms | 5% |
| 500 | 1,363 | none | 7 ms | 31% |
| 1,000 | 1,641 | 20% | 22 ms | 38% |
| 2,000 | 1,639 | 46% | 51 ms | 42% |

No accepted answer broke. With 2,000 callers the proxy has the most to do: 1.3 of its 2 cores, and at times 1.4, because it passes on every word and every refusal. The gateways use 0.8 of theirs.

**Not measured yet: long answers.** The streams of the mock last 0.36 seconds, so 500 callers bring 1,300 new requests a second. Answers of 20 seconds would bring 25, but each stream would send words for longer. Which of the two costs more has to be measured before
the first deployment, and the limit of 500 with it.

## The other parts

The rows of the console and of the traces are from Ubuntu, and the others from Windows: [which run](results.md).

| Part | Can do | Runs out first | For the launch we need ([our estimate](../../docs/operations-v1.md#capacity-plan)) |
|---|---|---|---|
| Control plane, 0.5 cores | About 150 requests a second with one query each | Its own CPU. Postgres is at 12% | Far less: only the console and new keys use it, never an LLM request |
| **The console:** a whole page of a team, as a browser gets it | About 25 a second. Whoever is alone has 95 of 100 pages within 98 ms | The CPU of the control plane, with its half a core. The console itself uses 0.6 of its core | A few a second: employees look at it, and no LLM request waits for it |
| The console alone, 1 core, without any question to the control plane | About 190 pages a second | Its own CPU | The same |
| What is behind a page, 0.5 cores: a day of a team, or its newest errors among 200,000 requests | About 70 a second | The CPU of the control plane | The same |
| The slowest page: a month of all teams together | 6 a second. One person waits 0.26 s, and ten at once 1.8 s | Postgres CPU | Only the Platform team can open it |
| Reading a team's page from the database, 2 cores | About 5,500 a second | Postgres CPU | Far less |
| Finding a key among 10,000 | About 14,000 a second | Postgres CPU | A few a minute |
| Usage records into the ledger | 30,000 a second from one ingester, 58,000 from two | The locks. **Four are slower than one: 23,000.** Each delivery adds to the same totals of a team, so they wait for each other | 17 a second |
| Traces into their database, with the summaries for the console | 2,200 a second from one ingester, 4,700 from two. Four are not faster | Postgres CPU | 17 a second |
| Audit entries, many teams | About 2,300 a second | Writing to disk, then CPU | A few a second |
| Audit entries, one team | **About 500 a second, however many callers** | The lock. Postgres is only at 28% | A few a second |
| Mock provider, 4 cores | About 5,400 answers a second with 2,000 callers. At 4,000 it was itself 259 ms late for 5 of 100 (run [afe2724](runs/afe2724/results.md)) | Its own CPU | See the last point below |

The ingester itself hardly works: 0.04 cores while the gateways answered 1,300 requests a second. The database does the work, so one ingester is enough for the launch and for ten times as much. A second one is there for safety, not for speed.

## Trade-offs

- **Row rules are cheap.** With one caller the page came at 2,351 a second with them and 2,290 without. Under load it was up to 6% slower, which is no more than the
  noise. For that we get a second lock between teams.
- **The audit log is exact, and pays with speed inside one team.** Each entry needs the hash of the one before, so writers of one team queue. Other teams do not notice. If a
  team ever needs more than 500 a second, its log could be split into several chains that are checked separately.
- **Less than one core makes a service slow even when it is idle.** Docker gives a service with half a core its share and then pauses it. An earlier test with one caller:

  | Control plane | Per second | p95 with 1 caller | Most per second |
  |---|---|---|---|
  | 0.5 cores | 175 | 44.0 ms | 209 |
  | 1 core | 310 | 3.8 ms | 475 |
  | 2 cores | 305 | 4.3 ms | 510, and never more than about one core used |

- **Python services grow by copies, not by cores.** One process uses one core. So a second copy helps, a second core does not.
- **Beyond the limit, callers wait and then fail.** With 200 callers, `/ready` gave up on some after its two seconds. The gateway refuses early instead.
- **The mock provider remembers every request**, so its memory grows during a step. That is on purpose: the list proves what reached a provider. `run.py` empties the list before each step.
- **The mock provider limits what we can say about the gateway.** Use no more than 2,000 callers for each copy of it, or we would measure the mock.

## Read the numbers with care

- One run on one PC, on which the load tool also ran. Differences below 10% mean nothing. A single high p99 can be anything.
- **Close other heavy programs first.** While the PC had only 1 GB of memory left, one run came out half as fast, and the p95 of 500 streams was 156 ms instead of 12.
- The first two seconds are not counted. All callers connect at the same instant there, as real ones never do.
- The delay is everything above the 360 ms that the mock takes on purpose. So it also contains the mock's own lateness, and the time in the network and in the load tool.
- Callers here do not pause: each sends the next request at once. Real users do, so "200 callers" is much more than 200 people.
- Streams of the mock last 0.36 seconds, and real answers many seconds. What that changes is [not measured yet](#the-gateway).

## Add a test for a new part

Add an entry to `TESTS` in `run.py`, and a limit in `compose.yaml` and `CORES`. Raise the load until something is at 100% or the time goes up sharply. A test that never reaches a limit has not
found one.
