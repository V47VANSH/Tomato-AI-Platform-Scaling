# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `afe2724` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds, and the one of `one-minute` a minute. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.1 / 2.5 / 3.3 | 0 | 0 | 2% | 13 MiB | 4% | 0.1 | - |
| 500 | 1,380 | 0.9 / 2.8 / 5.3 | 0 | 0 | 15% | 56 MiB | 5% | 0.9 | - |
| 1000 | 2,800 | 1.0 / 4.7 / 9.6 | 0 | 0 | 25% | 116 MiB | 5% | 1.7 | - |
| 2000 | 5,335 | 7.3 / 42.8 / 73.9 | 0 | 0 | 65% | 241 MiB | 6% | 4.2 | - |
| 4000 | 9,051 | 45.4 / 259.4 / 354.9 | 0 | 0 | 86% | 454 MiB | 4% | 5.1 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 1.6 / 4.2 / 5.9 | 0 | 0 | 7% | 36 MiB | 4% | 0.1 | - |
| 500 | 1,360 | 1.6 / 11.9 / 22.2 | 0 | 0 | 50% | 84 MiB | 4% | 1.0 | - |
| 1000 | 2,355 | 51.1 / 166.6 / 231.9 | 0 | 0 | 85% | 145 MiB | 5% | 1.4 | - |
| 2000 | 2,867 | 309.2 / 490.3 / 592.1 | 0 | 0 | 101% | 284 MiB | 4% | 1.5 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.6 / 4.0 / 6.4 | 0 | 0 | 4% | 277 MiB | 4% | 0.0 | - |
| 500 | 1,374 | 1.7 / 14.5 / 29.1 | 0 | 0 | 44% | 253 MiB | 4% | 0.5 | - |
| 1000 | 2,721 | 3.7 / 31.3 / 54.2 | 0 | 0 | 70% | 318 MiB | 4% | 1.0 | - |
| 2000 | 4,496 | 74.5 / 189.4 / 241.8 | 0 | 0 | 95% | 417 MiB | 5% | 1.6 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.0 / 5.2 / 11.0 | 0 | 0 | 6% | 32 MiB | 5% | 0.1 | - |
| 500 | 1,356 | 5.9 / 42.6 / 62.2 | 0 | 0 | 38% | 56 MiB | 5% | 1.1 | - |
| 1000 | 1,629 | 6.0 / 50.9 / 76.9 | 3643 | 0 | 44% | 72 MiB | 5% | 1.5 | - |
| 2000 | 1,574 | 12.6 / 97.7 / 185.8 | 13261 | 0 | 49% | 83 MiB | 7% | 1.9 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 1.9 / 3.6 / 4.8 | 0 | 0 | 4% | 76 MiB | 4% | 0.1 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 99 | 7.0 / 30.3 / 76.6 | 0 | 0 | 100% | 101 MiB | 8% | 0.6 | - |
| 4 | 101 | 18.9 / 92.9 / 97.2 | 0 | 0 | 101% | 101 MiB | 6% | 0.7 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 696 | 0.6 / 0.9 / 47.5 | 0 | 0 | 99% | 100 MiB | 4% | 0.2 | - |
| 10 | 745 | 5.5 / 57.8 / 78.9 | 0 | 0 | 99% | 104 MiB | 4% | 0.3 | - |
| 50 | 757 | 76.4 / 129.1 / 192.1 | 0 | 0 | 98% | 104 MiB | 4% | 0.3 | - |
| 200 | 693 | 272.6 / 471.2 / 604.1 | 0 | 0 | 97% | 111 MiB | 3% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 139 | 4.1 / 39.4 / 43.2 | 0 | 0 | 100% | 109 MiB | 10% | 0.1 | - |
| 10 | 144 | 76.8 / 115.0 / 187.3 | 0 | 0 | 100% | 110 MiB | 12% | 0.1 | - |
| 50 | 157 | 290.9 / 500.2 / 581.7 | 0 | 0 | 101% | 111 MiB | 13% | 0.1 | - |
| 200 | 97 | 783.7 / 1791.8 / 2035.2 | 0 | 573 | 98% | 117 MiB | 12% | 0.1 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,034 | 0.5 / 0.7 / 0.8 | 0 | 0 | 36% | 80 MiB | 36% | 0.3 | working 100% |
| 8 | 4,605 | 0.6 / 1.1 / 60.9 | 0 | 0 | 103% | 95 MiB | 103% | 1.0 | working 100% |
| 32 | 5,111 | 1.1 / 79.5 / 82.9 | 0 | 0 | 101% | 140 MiB | 101% | 0.8 | working 100% |
| 80 | 4,767 | 2.1 / 89.3 / 97.5 | 0 | 0 | 104% | 228 MiB | 104% | 0.8 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,063 | 0.4 / 0.7 / 0.8 | 0 | 0 | 37% | 83 MiB | 37% | 0.3 | working 100% |
| 8 | 4,825 | 0.6 / 0.9 / 61.2 | 0 | 0 | 104% | 97 MiB | 104% | 1.0 | working 100% |
| 32 | 5,552 | 1.0 / 78.7 / 83.7 | 0 | 0 | 105% | 139 MiB | 105% | 0.8 | working 100% |
| 80 | 4,460 | 2.2 / 89.6 / 99.5 | 0 | 0 | 104% | 222 MiB | 104% | 0.8 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 5,737 | 0.2 / 0.3 / 0.3 | 0 | 0 | 40% | 82 MiB | 40% | 0.3 | working 100% |
| 8 | 13,157 | 0.2 / 0.3 / 0.5 | 0 | 0 | 104% | 94 MiB | 104% | 0.7 | working 100% |
| 32 | 12,771 | 0.3 / 1.4 / 84.1 | 0 | 0 | 100% | 139 MiB | 100% | 0.5 | working 100% |
| 80 | 11,076 | 0.7 / 84.4 / 90.0 | 0 | 0 | 104% | 223 MiB | 104% | 0.5 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 407 | 2.0 / 3.2 / 14.8 | 0 | 0 | 20% | 85 MiB | 20% | 0.1 | IO WalSync 73% |
| 8 | 2,130 | 2.5 / 6.7 / 31.2 | 0 | 0 | 97% | 111 MiB | 97% | 0.5 | LWLock WALWrite 63% |
| 32 | 2,018 | 4.7 / 76.0 / 79.8 | 0 | 0 | 101% | 180 MiB | 101% | 0.4 | LWLock WALWrite 77% |
| 80 | 1,733 | 32.9 / 95.3 / 139.6 | 0 | 0 | 88% | 311 MiB | 88% | 0.3 | LWLock WALWrite 79% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 405 | 2.0 / 3.3 / 4.7 | 0 | 0 | 18% | 109 MiB | 18% | 0.1 | IO WalSync 70% |
| 8 | 456 | 15.3 / 27.5 / 55.8 | 0 | 0 | 28% | 129 MiB | 28% | 0.1 | Lock advisory 86% |
| 32 | 562 | 54.0 / 71.2 / 111.2 | 0 | 0 | 27% | 192 MiB | 27% | 0.1 | Lock advisory 96% |
| 80 | 534 | 140.6 / 173.0 / 285.5 | 0 | 0 | 28% | 316 MiB | 28% | 0.1 | Lock advisory 98% |
