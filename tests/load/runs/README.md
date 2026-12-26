# Every complete load run

One folder for each run, named after the commit that was measured. `results.md` has the numbers. The other files are the samples: CPU and memory of every container, once a second.
[What we learned from them](../README.md) uses the newest run of each test. The runs before `f37e1a3` were made under Windows.

| Run, oldest first | What was different | Worth knowing |
|---|---|---|
| [b5fb0a4](b5fb0a4/results.md) | Before the gateway existed. The mock provider had 2 cores | The mock was full at 2,000 callers, so it got 4 cores afterwards. |
| [dfdabb0](dfdabb0/results.md) | First run with gateways, limits of 1,000 requests, first two seconds counted | All callers connect at once at the beginning. That made p95 of 500 streams look like 60 ms, so the first two seconds are no longer counted |
| [1f149c2](1f149c2/results.md) | Limits of 500, first two seconds not counted | **A bad run, kept on purpose.** The PC had little memory left, and the database tests came out half as fast. With 2,000 streams and no limits, the gateway took healthy models for broken ones and refused everybody |
| [afe2724](afe2724/results.md) | 512 connections kept open instead of 256 | No refusals without limits, and the promised case for a whole minute |
| [2029dc5](2029dc5/results.md) | First run with limits, guardrails, usage and traces, and with the tests of their tables. The PC had little memory, so each test got a fresh copy of the platform, one after the other | One gateway with 500 streams was far slower: [a queue for connections to Redis](#what-went-wrong-with-500-streams). While the first five tests ran, containers of another program on the PC crashed and restarted all the time, so their numbers are a little too bad |
| [ec6d862](ec6d862/results.md) | 100 connections to Redis instead of 20. Only the tests with the gateway in them, because nothing else changed, and without `ten-minutes`, because the number of connections does not change what stays in memory | Under Windows, the newest for the gateway |
| [f37e1a3](f37e1a3/results.md) | First run on Ubuntu, and the first with the console. Only the tests of what had changed: the gateway, its settings, the traces, the console. In two parts, because the first began as a complete run and was stopped at `ten-minutes` | The same PC is much faster here near a limit, because Docker needs no virtual machine. So do not compare it with the runs above |
| [82e24c6](82e24c6/results.md) | The first run with everything that was built since: cache, tools, long answers. **Stopped before its end** | Postgres had 100 connections, our services held a good part of them, and 80 callers of `team-page` were turned away. It has 200 now. The numbers before that are complete |
| [28e868b](28e868b/results.md) | All tests on Ubuntu, with 200 connections to Postgres | With 2,000 callers on two gateways 95 of 100 waited up to 295 ms, and 48 in the run before. Repeated three times on the same commit: 58, 289 and 48 ms. The cause was found later: [Redis and its file](#redis-made-its-file-short-every-four-seconds) |
| [8394a05](8394a05/results.md) | **The newest complete run.** Redis makes its file short less often, copies of requests can go to another model, and personal data is found in Hindi too. First run with `with-copies` | With 2,000 callers 95 of 100 waited 37 ms. Three lines are worse than before: answers from the cache with 50 callers, 4,949 a second and 6,496 before, one gateway with 2,000 callers who want the answer in one piece, and the console alone, 180 pages and 200 before. We have not looked for the reasons. All are far above what the launch needs |

The samples of the first three runs were not kept. Since then `run.py` keeps them by itself.

## What went wrong with 2,000 streams

We repeated the test and looked at the gateway's log. This is one of 367 refused requests, without its ids:

```
status 503, 4553 ms, attempts: "mock-a-ok unreachable 2154 ms", "mock-a-ok skipped", "mock-b-ok unreachable 2000 ms", "mock-b-ok skipped"
```

Both models were healthy. The gateway had no CPU left to connect within its own limit of 2 seconds. After five such failures in a row it left both models alone for 30 seconds.

Then we changed only the number of free connections that are kept, and ran the test three times, one after the other:

| Kept connections | 500 streams: delay p50 / p95, ms | CPU | 2,000 streams: answers a second | Delay p50 / p95, ms |
|---|---|---|---|---|
| 512 | 2.9 / 26.4 | 70% | 2,509 | 408 / 768 |
| 256 | 6.3 / 39.8 | 74% | 1,320 | 718 / 2,989 |
| 512 | 5.6 / 28.3 | 78% | 2,217 | 517 / 786 |

With 1,000 streams there was no difference. Other programs were running, so compare these rows only with each other. The decision: [ADR 0035](../../../docs/decisions/0035-a-gateway-accepts-what-stays-fast-v1.md).

## What went wrong with 500 streams

Since run 2029dc5, every request is also checked against limits, searched for personal data, and recorded. In that run 500 streams through one gateway waited more than 100 ms longer, where it had been 2. The CPU was at 72%, and so we first
blamed the CPU. Then we measured the **old version again on the same evening**. It used as much CPU and was quick:

| 500 streams, one gateway with 2 cores | Answers a second | Delay p50 / p95, ms | CPU |
|---|---|---|---|
| Old version, its own run | 1,360 | 1.6 / 12 | 50% |
| Old version, same evening, twice | 1,357 and 1,368 | 4 / 26 and 3 / 24 | 71% and 72% |
| New version | 1,085 | 108 / 193 | 72% |

So something else made them wait. Each request now asks Redis twice, and the library opens only 10 connections for each core. We changed nothing but this number, and measured each one twice, in turn:

| Connections to Redis | Answers a second | Delay p50, ms | Delay p95, ms |
|---|---|---|---|
| 20, what the library takes | 1,237 and 1,195 | **56 and 58** | 107 and 127 |
| 50 | 1,346 and 1,327 | **5 and 8** | 48 and 59 |
| 100 | 1,326 and 1,313 | 8 and 11 | 65 and 56 |
| 200 | 1,316, 1,343, 1,336, 1,310 | 9, 9, 8, 10 | 87, 45, 65, 85 |
| 500 | 1,327 and 1,300 | 9 and 13 | 59 and 65 |

The requests had queued for a connection, while Redis used less than half of its core. A gateway now opens up to 100.

In run ec6d862, with 100 connections, 500 streams through one gateway waited 34 ms and 106 ms (p50 and p95), at 79% of its CPU: more than in the trials, because the PC had more to do that hour, and near a full CPU small things
count much. The way callers really go, through the proxy to two gateways, it was 8 and 45 ms.

## An outage that was none

Before run 2029dc5, 1,000 callers got thousands of refusals. The log of the gateway:

```
"Redis cannot count. This gateway counts alone, within small limits"   error: "the limits cannot be checked: context deadline exceeded"
"Redis counts again, and has all usage"                                outage: 14.9 s
```

Redis was well and used 27% of its core. But some of its answers came after more than 100 ms, because requests queued for those 20 connections, and one such answer was enough to take Redis for broken. The way back was slow too: the usage of that time
went to Redis one by one, slower than new usage came. Now a request asks up to five times, an outage begins only if nobody got an answer meanwhile, and 50 records go to Redis at once:

| 1,000 callers, in one piece, one gateway without its limits | Refused |
|---|---|
| Before, twice | 2,839 and 3,045 |
| After, in run 2029dc5 | 0 |

## Does anything stay in memory?

The test `ten-minutes` of run 2029dc5: 50 streams, 83,000 answers. The memory of each container in MiB, as an average of the minute:

| | 2nd minute | 4th | 6th | 8th | 10th | |
|---|---|---|---|---|---|---|
| First gateway | 35 | 36 | 36 | 36 | 37 | |
| Second gateway | 30 | 30 | 31 | 32 | 38 | See below |
| Ingester | 9 | 9 | 9 | 10 | 11 | See below |
| Control plane | 97 | 97 | 100 | 101 | 101 | |
| Proxy | 28 | 28 | 30 | 31 | 30 | |
| Redis | 25 | 27 | 29 | 32 | 35 | It remembers each request for an hour, 240 bytes each. After an hour it stays the same |
| Postgres | 104 | 121 | 138 | 156 | 178 | It fills its own cache, which is 128 MB at most |
| Mock provider | 25 | 41 | 60 | 77 | 96 | It remembers every request on purpose |

In the last minute the gateways handed over their first journal file, and rose. Ten minutes are too short to see whether that goes away. So we let a copy of the gateway do it every 15 to 20 seconds, with 200 streams for three minutes: 93,649 answers and
about nine files. **Its own memory stayed between 32 and 38 MiB, and was 33 and 34 half a minute later.** What rises and falls is Linux' copy of the file that was read, between 0 and 24 MiB, and Linux gives it up when somebody needs the room.
Two tests repeat this for every change: `TestRequestsLeaveNothingBehind` and `TestHandingOverLeavesNothingInMemory`.

## Trials that changed nothing

**Tidying up less often.** Go tidies its memory more often the smaller a program is. We let it do so four times less often (`GOGC=400`), while there were still 20 connections to Redis:

| 1,000 callers, in one piece | Answers a second | Delay p95, ms | Memory |
|---|---|---|---|
| As Go does by itself, twice | 1,700 and 1,593 | 500 and 604 | 153 and 158 MiB |
| Four times less often | 1,804 | 473 | 354 MiB |

The difference is no larger than between two equal runs, for twice the memory. So it stays as it is. The second run with the new value was stopped, because the PC had too little memory.

**A load tool with less memory.** For 2,000 callers k6 takes up to 680 MiB, and the PC had little left. It is a Go program too, so we told it to stay below 400 MiB (`GOMEMLIMIT`). It stayed at 432, but spent nine cores on tidying up, where 1.6 had been
enough, and half of the callers then seemed to wait 791 ms in place of 220. The number showed our tool and not the gateway, so the limit is not there.

## Redis made its file short every four seconds

At 2,000 callers the delay jumped between 48 and 295 ms, and nobody knew why. While we measured copies for a shadow, the same showed at 500 callers. Redis writes every change to a file, and when this is
longer than 64 MB and twice as long as after the last time, a second process writes it anew. With 1,300 requests a second that happened 37 times in 160 seconds. The second process shares the one core of Redis, and all requests wait for that core. Now it begins at 512 MB. Each
line is 40 seconds before and 30 seconds after the change, one behind the other on the same platform:

| Callers | Copies | Delay p50 / p95 / p99 before, ms | After |
|---|---|---|---|
| 500 | none | 2.7 / 20.3 / 106 | 2.5 / 6.1 / 9.4 |
| 500 | of every request | 9.6 / 297 / 511 | 3.3 / 12.8 / 26.5 |
| 500 | of 10 in 100 | 3.7 / 20.6 / 43.8 | 3.5 / 31.7 / 141 |
| 500 | none, again | 3.9 / 61.6 / 503 | 2.7 / 8.4 / 19.1 |
| 2,000 | none | not measured here | 5.9 / 34.3 / 50.8 |
| 2,000 | none, again | not measured here | 5.2 / 46.2 / 85.0 |

The line with 10 copies in 100 is worse after the change: one of the rare rewritings fell into its 30 seconds. So the pause is still there, about once a minute at this load. At the 17 requests a second that we expect it would come about once in an hour.
