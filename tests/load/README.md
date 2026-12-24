# Load tests: how much, and what runs out first

```
python tests/load/run.py                  everything, about 30 minutes
python tests/load/run.py audit            only the tests with this word in their name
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
| [`results.md`](results.md) | The newest complete run |
| [`runs/`](runs/README.md) | Every complete run with all samples, and what was special about it |

## The gateway

**The promise: with 50 streams at once, 95 of 100 callers wait less than 50 ms longer than the provider needs. Measured for a minute, through the proxy and two gateways: 3.6 ms.** This still contains about 2.5 ms that the
mock provider itself is late, so our own part is smaller.

One gateway on 2 cores, without its limits:

| Callers at once | Delay p95, streamed | Delay p95, in one piece | CPU, streamed |
|---|---|---|---|
| 50 | 4 ms | 4 ms | 7% |
| 500 | 12 ms | 15 ms | 50% |
| 1,000 | 167 ms | 31 ms | 85% |
| 2,000 | 490 ms | 189 ms | 101% |

- **The CPU runs out first.** The delay grows quickly above 500 streams, and the CPU is full above 1,000. Memory is no problem: 284 MiB with 2,000 streams.
- Through the proxy and two gateways, 500 streams had a p95 of 43 ms in this run, and 11 and 17 ms in two earlier ones.
- **So a gateway accepts 500 requests**, and says "come back in a second" to the others. With 2,000 callers on two gateways, those who got in waited 98 ms longer and nobody's answer broke; without the limits
  it would be about 490 ms for everybody. The three limits and their reasons: [ADR 0035](../../docs/decisions/0035-a-gateway-accepts-what-stays-fast-v1.md).
- **Collecting an answer costs less than streaming it.** The gateway always reads the provider's answer as a stream. For a caller who wants it in one piece it writes once instead of once for each word,
  and most of the work of a stream is Linux sending single words. The price is memory: 417 MiB instead of 284 at 2,000 callers.
- **An overloaded gateway can take a healthy provider for a broken one.** This happened in two earlier runs with 2,000 callers. With more connections kept open it did not happen again in three runs, and the limits prevent the overload.
- **New settings with 400 teams and 10,000 keys** come from the control plane about 100 times a second, in 30 ms. A gateway asks once for each change, so this is enough for dozens of gateways.
  Its copy on disk is 2.9 MB.

## The other parts

| Part | Can do | Runs out first | For the launch we need (our estimate) |
|---|---|---|---|
| Control plane, 0.5 cores | About 150 requests a second with one query each | Its own CPU. Postgres is at 10% | Far less: only the console and new keys use it, never an LLM request |
| Reading a team's page, 2 cores | About 4,500 a second | Postgres CPU | Far less |
| Finding a key among 10,000 | About 13,000 a second | Postgres CPU | A few a minute |
| Audit entries, many teams | About 2,000 a second | Writing to disk, then CPU | A few a second |
| Audit entries, one team | **About 500 a second, however many callers** | The lock. Postgres is only at 28% | A few a second |
| Mock provider, 4 cores | About 5,300 answers a second with 2,000 callers. At 4,000 it was itself 259 ms late for 5 of 100 (run [afe2724](runs/afe2724/results.md)) | Its own CPU | See the last point below |

## Trade-offs

- **Row rules are cheap.** With one caller the page came at 2,034 a second with them and 2,063 without. Under more load the difference is no larger than the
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
- Streams of the mock last 0.36 seconds. A real answer takes many seconds, so the same capacity holds far more open streams.

## Add a test for a new part

Add an entry to `TESTS` in `run.py`, and a limit in `compose.yaml` and `CORES`. Raise the load until something is at 100% or the time goes up sharply. A test that never reaches a limit has not
found one.
