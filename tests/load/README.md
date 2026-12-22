# Load tests: how much, and what runs out first

```
python tests/load/run.py                  everything, about 7 minutes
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
| [`results.md`](results.md) | The last full run. Every sample is in `raw/`, which Git ignores |

## What we learned

| Part | Can do | Runs out first | For the launch we need (our estimate) |
|---|---|---|---|
| Control plane, 0.5 cores | About 200 requests a second with one query each | Its own CPU. Postgres is at 10% | Far less: only the console and new keys use it, never an LLM request |
| Reading a team's page, 2 cores | About 4,500 a second | Postgres CPU | Far less |
| Finding a key among 10,000 | About 10,000 a second | Postgres CPU | A few a minute |
| Audit entries, many teams | About 1,800 a second | Writing to disk, then CPU | A few a second |
| Audit entries, one team | **About 290 a second, however many callers** | The lock. Postgres is only at 22% | A few a second |
| Mock provider, 2 cores | About 2,600 answers a second with 1,000 callers. At 2,000 callers it is full | Its own CPU | See the last point below |

## Trade-offs

- **Row rules are cheap.** With one caller the page came at 1,733 a second with them and 1,830 without: about 5%. Under more load the difference is smaller than the
  noise. For that we get a second lock between teams.
- **The audit log is exact, and pays with speed inside one team.** Each entry needs the hash of the one before, so writers of one team queue. Other teams do not notice. If a
  team ever needs more than 290 a second, its log could be split into several chains that are checked separately.
- **Less than one core makes a service slow even when it is idle.** Docker gives a service with half a core its share and then pauses it. Same test, one caller:

  | Control plane | Per second | p95 with 1 caller | Most per second |
  |---|---|---|---|
  | 0.5 cores | 175 | 44.0 ms | 209 |
  | 1 core | 310 | 3.8 ms | 475 |
  | 2 cores | 305 | 4.3 ms | 510, and never more than about one core used |

- **Python services grow by copies, not by cores.** One process uses one core. So a second copy helps, a second core does not.
- **Beyond the limit, callers wait and then fail.** With 200 callers, `/ready` gave up on some after its two seconds. The gateway must refuse early instead, which is part of the next
  stage.
- **The mock provider remembers every request**, so its memory grows with every request, up to 340 MiB in this test. That is on purpose: the list proves what reached a provider.
- **The mock provider limits what we can say about the gateway.** Use no more than 1,000 callers for each copy of it, or we would measure the mock.

## Read the numbers with care

- One run on one PC, on which the load tool also ran. Differences below 10% mean nothing. A single high p99 can be anything.
- Callers here do not pause: each sends the next request at once. Real users do, so "200 callers" is much more than 200 people.
- Streams of the mock last 0.36 seconds. A real answer takes many seconds, so the same capacity holds far more open streams.

## Add a test for a new part

Add an entry to `TESTS` in `run.py`, and a limit in `compose.yaml` and `CORES`. Raise the load until something is at 100% or the time goes up sharply. A test that never reaches a limit has not
found one.
