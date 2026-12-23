# Every complete load run

One folder for each run, named after the commit that was measured. `results.md` has the numbers. The other files are the samples: CPU and memory of every container, once a second.
[What we learned from them](../README.md) uses the newest run.

| Run, oldest first | What was different | Worth knowing |
|---|---|---|
| [b5fb0a4](b5fb0a4/results.md) | Before the gateway existed. The mock provider had 2 cores | The mock was full at 2,000 callers, so it got 4 cores afterwards. |
| [dfdabb0](dfdabb0/results.md) | First run with gateways, limits of 1,000 requests, first two seconds counted | All callers connect at once at the beginning. That made p95 of 500 streams look like 60 ms, so the first two seconds are no longer counted |
| [1f149c2](1f149c2/results.md) | Limits of 500, first two seconds not counted | **A bad run, kept on purpose.** The PC had little memory left, and the database tests came out half as fast. With 2,000 streams and no limits, the gateway took healthy models for broken ones and refused everybody |
| [afe2724](afe2724/results.md) | 512 connections kept open instead of 256 | The newest. No refusals without limits, and the promised case for a whole minute |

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
