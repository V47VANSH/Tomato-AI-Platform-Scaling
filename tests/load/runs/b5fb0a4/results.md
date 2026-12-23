# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `b5fb0a4` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds. Limits: mock-provider 2 cores, control-plane 0.5 cores, postgres 2 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.1 / 3.4 / 9.5 | 0 | 4% | 11 MiB | 5% | 0.2 | - |
| 500 | 1,376 | 1.6 / 20.1 / 1198.0 | 0 | 40% | 48 MiB | 8% | 1.3 | - |
| 1000 | 2,612 | 8.6 / 57.2 / 81.4 | 0 | 66% | 102 MiB | 5% | 2.1 | - |
| 2000 | 3,482 | 180.3 / 1107.4 / 1702.1 | 0 | 97% | 191 MiB | 8% | 3.3 | - |
| 4000 | 3,607 | 613.7 / 1662.1 / 2515.1 | 0 | 101% | 340 MiB | 8% | 2.7 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 398 | 0.9 / 1.8 / 50.6 | 0 | 98% | 64 MiB | 5% | 0.2 | - |
| 10 | 577 | 6.8 / 70.2 / 88.2 | 0 | 99% | 77 MiB | 4% | 0.3 | - |
| 50 | 511 | 93.4 / 197.7 / 674.2 | 0 | 100% | 80 MiB | 5% | 0.2 | - |
| 200 | 532 | 344.8 / 699.8 / 866.4 | 0 | 100% | 83 MiB | 2% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 175 | 2.9 / 44.0 / 47.3 | 0 | 99% | 73 MiB | 9% | 0.1 | - |
| 10 | 193 | 65.5 / 100.3 / 176.6 | 0 | 97% | 74 MiB | 10% | 0.1 | - |
| 50 | 209 | 202.3 / 523.5 / 890.5 | 0 | 98% | 84 MiB | 10% | 0.1 | - |
| 200 | 196 | 823.9 / 2082.3 / 2180.7 | 260 | 98% | 88 MiB | 11% | 0.1 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 1,733 | 0.5 / 0.8 / 1.0 | 0 | 39% | 57 MiB | 39% | 0.3 | working 100% |
| 8 | 4,301 | 0.6 / 1.1 / 63.6 | 0 | 104% | 69 MiB | 104% | 1.0 | working 100% |
| 32 | 4,704 | 1.0 / 80.5 / 84.1 | 0 | 101% | 114 MiB | 101% | 0.8 | working 100% |
| 80 | 4,352 | 1.9 / 91.9 / 104.1 | 0 | 104% | 200 MiB | 104% | 0.9 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 1,830 | 0.5 / 0.8 / 0.9 | 0 | 39% | 57 MiB | 39% | 0.3 | working 100% |
| 8 | 4,500 | 0.6 / 1.0 / 63.2 | 0 | 102% | 72 MiB | 102% | 1.0 | working 100% |
| 32 | 4,439 | 1.0 / 79.6 / 83.8 | 0 | 100% | 112 MiB | 100% | 0.9 | working 100% |
| 80 | 4,253 | 1.9 / 92.0 / 176.7 | 0 | 104% | 198 MiB | 104% | 0.9 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 5,109 | 0.2 / 0.3 / 0.4 | 0 | 41% | 57 MiB | 41% | 0.3 | working 100% |
| 8 | 9,665 | 0.2 / 0.4 / 1.9 | 0 | 100% | 70 MiB | 100% | 0.7 | working 100% |
| 32 | 10,405 | 0.3 / 2.6 / 84.9 | 0 | 97% | 115 MiB | 97% | 0.6 | working 100% |
| 80 | 10,054 | 0.7 / 86.0 / 91.1 | 0 | 104% | 198 MiB | 104% | 0.6 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 254 | 3.9 / 4.6 / 5.1 | 0 | 17% | 59 MiB | 17% | 0.1 | IO WalSync 80% |
| 8 | 1,523 | 5.1 / 6.3 / 9.2 | 0 | 78% | 82 MiB | 78% | 0.4 | LWLock WALWrite 69% |
| 32 | 1,822 | 7.0 / 70.7 / 75.6 | 0 | 105% | 150 MiB | 105% | 0.4 | LWLock WALWrite 79% |
| 80 | 1,793 | 11.9 / 93.9 / 103.6 | 0 | 98% | 282 MiB | 98% | 0.4 | LWLock WALWrite 79% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|
| 1 | 282 | 3.5 / 4.1 / 4.7 | 0 | 16% | 83 MiB | 16% | 0.1 | IO WalSync 64% |
| 8 | 290 | 27.4 / 30.8 / 34.6 | 0 | 24% | 102 MiB | 24% | 0.1 | Lock advisory 88% |
| 32 | 301 | 106.1 / 115.7 / 139.2 | 0 | 21% | 162 MiB | 21% | 0.1 | Lock advisory 96% |
| 80 | 276 | 279.6 / 311.1 / 448.5 | 0 | 22% | 284 MiB | 22% | 0.1 | Lock advisory 98% |
