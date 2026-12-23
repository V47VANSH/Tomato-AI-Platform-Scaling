# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `1f149c2` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.3 / 2.4 / 3.0 | 0 | 0 | 1% | 14 MiB | 4% | 0.1 | - |
| 500 | 1,381 | 1.0 / 2.7 / 4.2 | 0 | 0 | 14% | 54 MiB | 5% | 0.9 | - |
| 1000 | 2,750 | 1.0 / 3.8 / 7.1 | 0 | 0 | 26% | 115 MiB | 4% | 1.6 | - |
| 2000 | 5,474 | 1.4 / 18.2 / 34.3 | 0 | 0 | 58% | 232 MiB | 5% | 3.9 | - |
| 4000 | 8,804 | 37.1 / 287.7 / 403.2 | 0 | 0 | 93% | 448 MiB | 6% | 5.4 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 1.7 / 5.0 / 11.1 | 0 | 0 | 6% | 33 MiB | 4% | 0.1 | - |
| 500 | 1,364 | 1.7 / 13.1 / 24.3 | 0 | 0 | 54% | 83 MiB | 4% | 1.1 | - |
| 1000 | 2,142 | 101.1 / 246.1 / 304.8 | 0 | 0 | 95% | 149 MiB | 6% | 1.6 | - |
| 2000 | 1,138 | 404.4 / 4453.8 / 4845.2 | 2000 | 0 | 0% | 265 MiB | 4% | 0.0 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.6 / 3.3 / 4.4 | 0 | 0 | 4% | 255 MiB | 4% | 0.0 | - |
| 500 | 1,381 | 1.2 / 5.3 / 9.9 | 0 | 0 | 34% | 244 MiB | 4% | 0.4 | - |
| 1000 | 2,706 | 2.8 / 32.2 / 69.7 | 0 | 0 | 65% | 310 MiB | 4% | 0.8 | - |
| 2000 | 3,204 | 99.1 / 1334.0 / 2155.8 | 0 | 0 | 94% | 420 MiB | 5% | 1.2 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 139 | 1.9 / 3.3 / 4.0 | 0 | 0 | 4% | 29 MiB | 4% | 0.1 | - |
| 500 | 1,358 | 1.9 / 11.4 / 18.8 | 0 | 0 | 33% | 56 MiB | 4% | 1.1 | - |
| 1000 | 1,600 | 16.0 / 87.8 / 129.2 | 3604 | 0 | 51% | 68 MiB | 6% | 1.5 | - |
| 2000 | 1,469 | 89.2 / 332.1 / 441.5 | 11385 | 0 | 55% | 79 MiB | 6% | 1.7 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 92 | 7.9 / 32.2 / 43.3 | 0 | 0 | 99% | 89 MiB | 7% | 0.6 | - |
| 4 | 89 | 23.6 / 94.7 / 104.7 | 0 | 0 | 100% | 99 MiB | 8% | 0.7 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 466 | 0.8 / 1.8 / 47.6 | 0 | 0 | 98% | 100 MiB | 4% | 0.2 | - |
| 10 | 331 | 8.8 / 99.6 / 178.5 | 0 | 0 | 100% | 98 MiB | 6% | 0.2 | - |
| 50 | 590 | 83.9 / 183.5 / 196.7 | 0 | 0 | 99% | 103 MiB | 4% | 0.2 | - |
| 200 | 540 | 300.0 / 506.8 / 1208.7 | 0 | 0 | 101% | 110 MiB | 4% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 60 | 7.1 / 66.0 / 92.5 | 0 | 0 | 100% | 108 MiB | 11% | 0.1 | - |
| 10 | 37 | 213.1 / 599.0 / 690.4 | 0 | 0 | 100% | 108 MiB | 14% | 0.0 | - |
| 50 | 128 | 361.0 / 592.1 / 688.2 | 0 | 0 | 100% | 110 MiB | 14% | 0.1 | - |
| 200 | 30 | 1015.9 / 2061.7 / 2185.4 | 0 | 778 | 101% | 115 MiB | 13% | 0.1 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,943 | 0.5 / 0.8 / 0.9 | 0 | 0 | 37% | 89 MiB | 37% | 0.3 | working 100% |
| 8 | 3,248 | 0.8 / 1.9 / 62.3 | 0 | 0 | 103% | 106 MiB | 103% | 1.0 | working 100% |
| 32 | 3,352 | 1.5 / 82.0 / 86.2 | 0 | 0 | 99% | 146 MiB | 99% | 0.8 | working 100% |
| 80 | 2,812 | 3.6 / 98.7 / 188.7 | 0 | 0 | 103% | 233 MiB | 103% | 0.8 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,018 | 0.9 / 1.3 / 3.0 | 0 | 0 | 36% | 90 MiB | 36% | 0.3 | working 100% |
| 8 | 2,198 | 0.9 / 9.6 / 65.9 | 0 | 0 | 84% | 102 MiB | 84% | 1.1 | working 100% |
| 32 | 2,964 | 1.4 / 81.8 / 90.0 | 0 | 0 | 101% | 144 MiB | 101% | 0.9 | working 100% |
| 80 | 3,039 | 2.7 / 98.0 / 189.1 | 0 | 0 | 101% | 232 MiB | 101% | 0.9 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 3,324 | 0.3 / 0.4 / 0.8 | 0 | 0 | 42% | 88 MiB | 42% | 0.3 | working 100% |
| 8 | 7,716 | 0.3 / 0.7 / 57.7 | 0 | 0 | 103% | 103 MiB | 103% | 0.7 | working 100% |
| 32 | 8,731 | 0.4 / 3.2 / 84.9 | 0 | 0 | 103% | 144 MiB | 103% | 0.6 | working 100% |
| 80 | 7,104 | 0.7 / 86.9 / 101.6 | 0 | 0 | 102% | 226 MiB | 102% | 0.6 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 305 | 3.1 / 4.3 / 5.9 | 0 | 0 | 28% | 92 MiB | 28% | 0.1 | working 64% |
| 8 | 942 | 4.5 / 49.2 / 60.9 | 0 | 0 | 103% | 112 MiB | 103% | 0.3 | working 57% |
| 32 | 533 | 87.8 / 99.9 / 112.0 | 0 | 0 | 102% | 174 MiB | 102% | 0.2 | LWLock WALWrite 72% |
| 80 | 1,390 | 85.4 / 100.8 / 186.8 | 0 | 0 | 104% | 302 MiB | 104% | 0.4 | LWLock WALWrite 58% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 470 | 2.0 / 2.9 / 3.4 | 0 | 0 | 20% | 105 MiB | 20% | 0.1 | IO WalSync 70% |
| 8 | 307 | 16.5 / 94.4 / 108.7 | 0 | 0 | 22% | 122 MiB | 22% | 0.1 | Lock advisory 85% |
| 32 | 500 | 63.2 / 76.2 / 90.1 | 0 | 0 | 30% | 185 MiB | 30% | 0.1 | Lock advisory 96% |
| 80 | 458 | 163.4 / 223.1 / 375.0 | 0 | 0 | 35% | 326 MiB | 35% | 0.2 | Lock advisory 98% |
