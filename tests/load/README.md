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

**The promise: with 50 streams at once, 95 of 100 callers wait less than 50 ms longer than the provider needs. Measured for a minute, through the proxy and two gateways: 5.7 ms.** This still contains about 3 ms that the
mock provider itself is late, so our own part is smaller. Each of these requests was checked against limits and budgets, searched for personal data, written to a journal and recorded.

One gateway on 2 cores, without its limits:

| Callers at once | Answers a second | Delay p95, streamed | Delay p95, in one piece | CPU, streamed |
|---|---|---|---|---|
| 50 | 135 | 5 ms | 7 ms | 7% |
| 500 | 1,365 | 11 ms | 8 ms | 51% |
| 1,000 | 2,364 | 140 ms | 117 ms | 87% |
| 2,000 | 2,129 | 689 ms, and 26% refused | 877 ms, and 5% refused | 86% |

- **All numbers here are from Ubuntu**, with the whole platform beside it: [run 8394a05](runs/8394a05/results.md). Runs under Windows on the same PC were much slower near a limit, because Docker runs in a virtual machine there.
- **The CPU runs out first,** at about 2,400 streamed answers a second. We expect 17 a second at the launch.
- **Limits, guardrails and records cost about a fifth more CPU:** 1.27 ms for each streamed answer, and 1.05 without them, both measured on the same evening under Windows. On Ubuntu a streamed answer takes 0.75 ms, and took 0.68 before the cache, access lists and rules for each team were added.
- **Near that point everything queues.** With 500 streams the CPU is half busy, and half of the callers wait 3 ms. With 1,000 it is nearly nine tenths busy, and half of them wait 67 ms. Memory is no problem: 325 MiB with 2,000 streams.
- **So a gateway accepts 500 requests**, 300 of them from one team, and says "come back in a second" to the others. The three limits and their reasons: [ADR 0035](../../docs/decisions/0035-a-gateway-accepts-what-stays-fast-v1.md).
- **Collecting an answer costs less than streaming it.** The gateway always reads the provider's answer as a stream. For a caller who wants it in one piece it writes once instead of once for each word,
  and most of the work of a stream is Linux sending single words.
- **An overloaded gateway can take a healthy neighbour for a broken one,** because it reads the answers too late itself. Without limits this happened with a provider, and later with Redis. It is also where the refusals in this table come from: when 2,000
  callers arrive in the same instant, nobody gets an answer from Redis within half a second. The gateway then counts alone for some seconds, within a small allowance. The limits prevent that: with 1,000 callers on two gateways there are hardly more refusals than
  before Redis was asked at all (3,643 then, 4,004 now). [What went wrong, and how we found it](runs/README.md#an-outage-that-was-none).
- **New settings with 400 teams and 10,000 keys** come from the control plane about 100 times a second, in 13 ms. A gateway asks once for each change, so this is enough for dozens of gateways.
  Its copy on disk is 2.9 MB.

Through the proxy, to two gateways with their normal limits, all from one team:

| Callers at once | Answers a second | Refused at once | Delay p95 of the others | CPU of each gateway |
|---|---|---|---|---|
| 50 | 135 | none | 5 ms | 5% |
| 500 | 1,370 | none | 8 ms | 31% |
| 1,000 | 1,639 | 20% | 27 ms | 41% |
| 2,000 | 1,632 | 46% | 37 ms | 46% |

No accepted answer broke. **At 2,000 the delay used to jump** between about 50 and 290 ms. Redis was [making its file short every four seconds](runs/README.md#redis-made-its-file-short-every-four-seconds). It does so seldom now, and the three runs since then gave 34, 46 and 37 ms. With 2,000 callers the proxy has the most to do: 1.2 of its 2 cores, and at times 1.5, because it passes on every word and every refusal. The gateways use 0.8 of theirs.

**Long answers cost little.** The streams above last 0.36 seconds, so 500 callers bring 1,300 new requests a second. With answers of 20 seconds, 50 words a second, one gateway shows:

| Open streams | New requests a second | Delay p95 | CPU |
|---|---|---|---|
| 50 | 2 | 5 ms | 10% |
| 500 | 17 | 4 ms | 33% |
| 1,000 | 34 | 17 ms | 62% |

So sending words costs less than starting requests, and the limit of 500 for each gateway leaves room. 17 new requests a second is also what we expect at the launch.

**Trying another model with copies of the requests.** Here it gets a copy of every request, the most that a route can ask for. The callers get their answers from the usual model:

| Callers at once | Delay p95 / p99 with copies | Without |
|---|---|---|
| 50 | 5 / 6 ms | 6 / 7 ms |
| 500 | 23 / 137 ms | 8 / 12 ms |

With 50 callers nobody notices it. With 500, 1 of 100 waits clearly longer. Redis counts the copies too and so has more to write, which makes its pauses more frequent; that is our guess, and not measured. A route normally asks for far fewer copies.

## The cache

One gateway on 2 cores, with our two small models on 2 cores of their own:

| Case | Callers | A second | p95 |
|---|---|---|---|
| **The same question again.** No provider is asked, so this is the whole time | 1 | 1,362 | 1 ms |
| | 50 | 4,949 | 15 ms |
| | 500 | 3,838 | 455 ms |
| **Every question is new, but like the others.** The dearest case: the small models read it, and then a provider answers. The time is what we add | 1 | 3 | 49 ms |
| | 50 | 135 | 37 ms |
| | 200 | 538 | 41 ms |

- **Even the dearest case stays below 50 ms, but only just.** Only one search in each gateway asks the small models at a time, and the others are a miss at once. A miss costs one request, a queue would cost everybody time.
- A question about one person never comes from the cache, and so waits for none of this. The tables above use such questions.

## The other parts

All numbers: [results](results.md).

| Part | Can do | Runs out first | For the launch we need ([our estimate](../../docs/operations-v5.md#capacity-plan)) |
|---|---|---|---|
| Control plane, 0.5 cores | About 240 requests a second with one query each | Its own CPU. Postgres is at 16% | Far less: only the console and new keys use it, never an LLM request |
| **The console:** a whole page of a team, as a browser gets it | About 25 a second. Whoever is alone has 95 of 100 pages within 100 ms | The CPU of the control plane, with its half a core. The console itself uses 0.7 of its core | A few a second: employees look at it, and no LLM request waits for it |
| The console alone, 1 core, without any question to the control plane | About 180 pages a second | Its own CPU | The same |
| What is behind a page, 0.5 cores: a day of a team, or its newest errors among 200,000 requests | About 75 and 55 a second | The CPU of the control plane | The same |
| The slowest page: a month of all teams together | 5 a second. One person waits 0.3 s, and ten at once 2.4 s | Postgres CPU | Only the Platform team can open it |
| Calls of a tool, through the proxy and the gateway for tools, 1 core | About 1,900 a second. Whoever is alone waits 1 ms, and with 50 at once 95 of 100 wait less than 72 ms | Its own CPU | A few for each run of an agent |
| Reading a team's page from the database, 2 cores | 6,400 to 8,700 a second | Postgres CPU | Far less |
| Finding a key among 10,000 | 11,000 to 17,000 a second | Postgres CPU | A few a minute |
| Usage records into the ledger | 28,000 to 37,000 a second from one ingester, 34,000 to 58,000 from two, in two runs | The locks. **Four are slower than one: about 20,000.** Each delivery adds to the same totals of a team, so they wait for each other | 17 a second |
| Traces into their database, with the summaries for the console | 2,400 a second from one ingester, 4,500 from two. Four are not faster | Postgres CPU | 17 a second |
| Audit entries, many teams | About 1,800 to 3,700 a second | CPU, and writing to disk | A few a second |
| Audit entries, one team | **470 to 2,100 a second** | The lock. Postgres is never above 60% | A few a second |
| Mock provider, 4 cores | About 5,400 answers a second with 2,000 callers. At 4,000 it was itself 259 ms late for 5 of 100 (run [afe2724](runs/afe2724/results.md)) | Its own CPU | See the last point below |

The ingester itself hardly works: 0.04 cores while the gateways answered 1,300 requests a second. The database does the work, so one ingester is enough for the launch and for ten times as much. A second one is there for safety, not for speed.

## Trade-offs

- **Row rules are cheap.** With one caller the page came at 4,688 a second with them and 4,880 without. When Postgres is full it was about 6% slower, and up to 14% in the run before. For that we get a second lock between teams.
- **The audit log is exact, and pays with speed inside one team.** Each entry needs the hash of the one before, so writers of one team queue. Other teams do not notice. If a
  team ever needs more than 450 a second, its log could be split into several chains that are checked separately.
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
- **Not measured: agents and the support chat.** A team may run four agents at once, so their number is a limit we set, and the time is that of the models they ask.

## Add a test for a new part

Add an entry to `TESTS` in `run.py`, and a limit in `compose.yaml` and `CORES`. Raise the load until something is at 100% or the time goes up sharply. A test that never reaches a limit has not
found one.
