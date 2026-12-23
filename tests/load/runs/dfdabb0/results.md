# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `dfdabb0` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.0 / 2.5 / 4.8 | 0 | 0 | 2% | 13 MiB | 4% | 0.1 | - |
| 500 | 1,400 | 0.9 / 3.1 / 10.8 | 0 | 0 | 13% | 51 MiB | 4% | 0.8 | - |
| 1000 | 2,700 | 1.1 / 12.1 / 80.5 | 0 | 0 | 26% | 105 MiB | 4% | 1.5 | - |
| 2000 | 5,363 | 2.1 / 31.6 / 65.8 | 0 | 0 | 54% | 209 MiB | 5% | 3.0 | - |
| 4000 | 7,547 | 104.6 / 485.2 / 747.7 | 0 | 0 | 83% | 380 MiB | 9% | 4.5 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.7 / 4.8 / 68.9 | 0 | 0 | 6% | 35 MiB | 4% | 0.1 | - |
| 500 | 1,340 | 1.9 / 25.8 / 183.6 | 0 | 0 | 58% | 82 MiB | 6% | 1.1 | - |
| 1000 | 2,226 | 65.0 / 235.3 / 359.3 | 0 | 0 | 90% | 150 MiB | 5% | 1.6 | - |
| 2000 | 2,336 | 306.8 / 2107.2 / 2912.2 | 0 | 0 | 101% | 280 MiB | 5% | 1.0 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.6 / 4.3 / 7.8 | 0 | 0 | 4% | 267 MiB | 4% | 0.1 | - |
| 500 | 1,326 | 1.6 / 97.8 / 332.8 | 0 | 0 | 52% | 239 MiB | 4% | 0.3 | - |
| 1000 | 1,274 | 92.4 / 1796.8 / 2755.3 | 0 | 0 | 94% | 289 MiB | 6% | 0.5 | - |
| 2000 | 2,302 | 266.8 / 1670.8 / 1967.7 | 0 | 0 | 100% | 385 MiB | 5% | 0.9 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.8 / 5.8 / 94.8 | 0 | 0 | 4% | 34 MiB | 3% | 0.1 | - |
| 500 | 1,325 | 1.9 / 59.8 / 409.1 | 0 | 0 | 33% | 60 MiB | 5% | 1.0 | - |
| 1000 | 1,624 | 4.3 / 36.0 / 72.9 | 4002 | 0 | 42% | 71 MiB | 5% | 1.2 | - |
| 2000 | 1,556 | 10.4 / 258.0 / 465.8 | 12691 | 0 | 49% | 74 MiB | 5% | 1.6 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 94 | 7.3 / 33.3 / 67.1 | 0 | 0 | 98% | 96 MiB | 7% | 0.6 | - |
| 4 | 97 | 20.4 / 92.6 / 97.2 | 0 | 0 | 99% | 96 MiB | 8% | 0.7 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 642 | 0.6 / 1.0 / 48.8 | 0 | 0 | 101% | 96 MiB | 3% | 0.2 | - |
| 10 | 727 | 5.4 / 58.0 / 82.3 | 0 | 0 | 100% | 106 MiB | 4% | 0.3 | - |
| 50 | 775 | 76.6 / 101.7 / 186.1 | 0 | 0 | 100% | 106 MiB | 4% | 0.2 | - |
| 200 | 710 | 271.4 / 414.0 / 500.3 | 0 | 0 | 98% | 112 MiB | 4% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 124 | 4.2 / 40.5 / 79.1 | 0 | 0 | 97% | 99 MiB | 10% | 0.1 | - |
| 10 | 158 | 75.1 / 108.9 / 189.5 | 0 | 0 | 101% | 110 MiB | 12% | 0.1 | - |
| 50 | 162 | 290.5 / 506.3 / 746.3 | 0 | 0 | 100% | 114 MiB | 12% | 0.1 | - |
| 200 | 141 | 1103.4 / 1917.1 / 2006.0 | 0 | 326 | 100% | 116 MiB | 11% | 0.1 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,271 | 0.4 / 0.6 / 0.7 | 0 | 0 | 36% | 75 MiB | 36% | 0.3 | working 100% |
| 8 | 5,215 | 0.6 / 0.8 / 61.2 | 0 | 0 | 103% | 90 MiB | 103% | 1.1 | working 100% |
| 32 | 5,585 | 1.0 / 77.8 / 83.6 | 0 | 0 | 105% | 135 MiB | 105% | 0.8 | working 100% |
| 80 | 5,318 | 2.0 / 88.0 / 93.1 | 0 | 0 | 105% | 222 MiB | 105% | 0.8 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,279 | 0.4 / 0.6 / 0.7 | 0 | 0 | 35% | 78 MiB | 35% | 0.3 | working 100% |
| 8 | 5,534 | 0.5 / 0.8 / 60.4 | 0 | 0 | 102% | 92 MiB | 102% | 1.1 | working 100% |
| 32 | 5,997 | 0.9 / 78.6 / 83.2 | 0 | 0 | 102% | 133 MiB | 102% | 0.8 | working 100% |
| 80 | 5,720 | 1.9 / 87.8 / 92.1 | 0 | 0 | 105% | 221 MiB | 105% | 0.8 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 6,289 | 0.1 / 0.2 / 0.3 | 0 | 0 | 39% | 77 MiB | 39% | 0.2 | working 100% |
| 8 | 13,747 | 0.2 / 0.3 / 0.4 | 0 | 0 | 103% | 92 MiB | 103% | 0.7 | working 100% |
| 32 | 14,190 | 0.3 / 0.9 / 85.2 | 0 | 0 | 104% | 132 MiB | 104% | 0.5 | working 100% |
| 80 | 12,205 | 0.6 / 84.1 / 89.2 | 0 | 0 | 102% | 217 MiB | 102% | 0.5 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 485 | 2.0 / 2.7 / 3.2 | 0 | 0 | 21% | 84 MiB | 21% | 0.1 | working 50% |
| 8 | 1,830 | 2.8 / 5.4 / 45.4 | 0 | 0 | 100% | 106 MiB | 100% | 0.3 | LWLock WALWrite 59% |
| 32 | 2,043 | 4.3 / 78.0 / 81.9 | 0 | 0 | 99% | 178 MiB | 99% | 0.4 | LWLock WALWrite 78% |
| 80 | 1,957 | 9.3 / 94.4 / 106.1 | 0 | 0 | 102% | 307 MiB | 102% | 0.4 | LWLock WALWrite 68% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 563 | 1.7 / 2.3 / 2.6 | 0 | 0 | 17% | 107 MiB | 17% | 0.1 | IO WalSync 64% |
| 8 | 598 | 12.9 / 17.1 / 19.4 | 0 | 0 | 25% | 127 MiB | 25% | 0.1 | Lock advisory 84% |
| 32 | 592 | 52.3 / 60.6 / 79.3 | 0 | 0 | 25% | 190 MiB | 25% | 0.1 | Lock advisory 97% |
| 80 | 328 | 155.9 / 870.8 / 1352.5 | 0 | 0 | 19% | 313 MiB | 19% | 0.1 | Lock advisory 98% |
