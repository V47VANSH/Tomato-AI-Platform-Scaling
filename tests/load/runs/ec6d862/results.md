# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `ec6d862` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds, `one-minute` a minute and `ten-minutes` ten. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores. The PC had little memory, so the run was done in parts, each with a fresh copy of the platform. Only these tests, because only their part of the platform has changed.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.0 / 2.3 / 2.9 | 0 | 0 | 1% | 13 MiB | 4% | 0.1 | - |
| 500 | 1,400 | 1.0 / 3.3 / 54.0 | 0 | 0 | 14% | 54 MiB | 4% | 0.9 | - |
| 1000 | 2,789 | 1.0 / 4.8 / 9.7 | 0 | 0 | 26% | 98 MiB | 4% | 1.8 | - |
| 2000 | 5,430 | 1.6 / 48.4 / 91.2 | 0 | 0 | 56% | 179 MiB | 5% | 3.9 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 2.5 / 7.3 / 15.5 | 0 | 0 | 8% | 50 MiB | 5% | 0.1 | - |
| 500 | 1,245 | 34.0 / 105.5 / 136.8 | 0 | 0 | 79% | 99 MiB | 27% | 1.2 | - |
| 1000 | 1,349 | 327.9 / 669.1 / 785.3 | 0 | 0 | 89% | 187 MiB | 24% | 1.0 | - |
| 2000 | 1,796 | 98.6 / 308.2 / 575.8 | 10400 | 0 | 97% | 265 MiB | 53% | 1.6 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 139 | 2.7 / 8.0 / 39.3 | 0 | 0 | 7% | 36 MiB | 6% | 0.1 | - |
| 500 | 1,356 | 5.4 / 33.5 / 69.4 | 0 | 0 | 55% | 102 MiB | 25% | 0.7 | - |
| 1000 | 1,794 | 147.7 / 625.9 / 668.5 | 0 | 0 | 86% | 172 MiB | 34% | 0.7 | - |
| 2000 | 2,201 | 57.2 / 768.7 / 866.2 | 7160 | 0 | 94% | 301 MiB | 31% | 1.1 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 137 | 3.1 / 5.3 / 7.6 | 0 | 0 | 6% | 39 MiB | 6% | 0.1 | - |
| 500 | 1,335 | 7.6 / 44.7 / 71.8 | 0 | 0 | 46% | 64 MiB | 25% | 1.2 | - |
| 1000 | 1,562 | 21.0 / 80.8 / 116.4 | 3687 | 0 | 54% | 76 MiB | 29% | 1.2 | - |
| 2000 | 1,449 | 96.6 / 226.3 / 308.9 | 12248 | 0 | 61% | 86 MiB | 32% | 1.6 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.2 / 5.7 / 15.3 | 0 | 0 | 6% | 40 MiB | 6% | 0.1 | - |
