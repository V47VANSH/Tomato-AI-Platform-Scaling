# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `f37e1a3` on Linux 7.0.0-56-generic, 16 logical cores, Docker with 14.9 GB. Each step lasted 10 seconds, `one-minute` a minute. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores, portal 1 cores. Only the tests of what has changed since the last run, in two parts, each with a fresh copy of the platform.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.4 / 2.9 / 3.8 | 0 | 0 | 2% | 11 MiB | 5% | 0.1 | - |
| 500 | 1,400 | 0.9 / 3.0 / 8.2 | 0 | 0 | 14% | 54 MiB | 6% | 0.8 | - |
| 1000 | 2,712 | 1.1 / 4.3 / 7.0 | 0 | 0 | 22% | 100 MiB | 5% | 1.3 | - |
| 2000 | 5,403 | 1.4 / 7.0 / 17.0 | 0 | 0 | 40% | 190 MiB | 5% | 2.1 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.9 / 5.3 / 6.3 | 0 | 0 | 8% | 41 MiB | 9% | 0.1 | - |
| 500 | 1,351 | 3.2 / 11.7 / 18.0 | 0 | 0 | 46% | 106 MiB | 21% | 0.7 | - |
| 1000 | 2,407 | 64.1 / 108.3 / 120.5 | 0 | 0 | 76% | 163 MiB | 34% | 1.2 | - |
| 2000 | 2,205 | 251.5 / 816.4 / 899.2 | 4109 | 0 | 93% | 275 MiB | 34% | 1.2 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 2.8 / 5.4 / 6.4 | 0 | 0 | 6% | 270 MiB | 7% | 0.0 | - |
| 500 | 1,357 | 2.3 / 11.5 / 20.0 | 0 | 0 | 36% | 136 MiB | 18% | 0.3 | - |
| 1000 | 2,512 | 29.0 / 106.1 / 135.0 | 0 | 0 | 65% | 189 MiB | 31% | 0.7 | - |
| 2000 | 2,714 | 142.3 / 857.0 / 1105.7 | 2146 | 0 | 82% | 292 MiB | 35% | 0.7 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 137 | 2.9 / 4.9 / 5.6 | 0 | 0 | 5% | 35 MiB | 8% | 0.1 | - |
| 500 | 1,363 | 2.2 / 6.9 / 13.1 | 0 | 0 | 31% | 66 MiB | 22% | 0.8 | - |
| 1000 | 1,641 | 2.6 / 22.0 / 47.8 | 4003 | 0 | 38% | 78 MiB | 26% | 1.1 | - |
| 2000 | 1,639 | 5.0 / 51.3 / 92.2 | 13956 | 0 | 42% | 84 MiB | 26% | 1.1 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.2 / 5.9 / 8.1 | 0 | 0 | 5% | 76 MiB | 8% | 0.1 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 113 | 5.9 / 19.2 / 42.1 | 0 | 0 | 102% | 117 MiB | 8% | 0.8 | - |
| 4 | 125 | 13.7 / 79.8 / 93.0 | 0 | 0 | 101% | 116 MiB | 8% | 0.7 | - |

### console-api

How often can the numbers of a team's Overview be read, with a month of data of 40 busy teams?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 67 | 11.9 / 25.9 / 81.8 | 0 | 0 | 101% | 125 MiB | 23% | 0.0 | - |
| 10 | 76 | 107.6 / 212.7 / 296.3 | 0 | 0 | 100% | 114 MiB | 34% | 0.0 | - |
| 50 | 75 | 622.6 / 1097.2 / 1493.9 | 0 | 0 | 100% | 127 MiB | 37% | 0.0 | - |

### console-api-month

The slowest page: a month of all teams together.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4 | 239.8 / 258.1 / 297.8 | 0 | 0 | 9% | 124 MiB | 51% | 0.0 | - |
| 10 | 6 | 1517.3 / 1800.6 / 1884.1 | 0 | 0 | 15% | 131 MiB | 99% | 0.0 | - |
| 50 | 5 | 10301.6 / 12297.6 / 12742.7 | 0 | 0 | 16% | 136 MiB | 99% | 0.0 | - |

### console-api-traces

The newest errors among 200,000 requests of the last day.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 66 | 9.6 / 42.4 / 77.0 | 0 | 0 | 100% | 134 MiB | 14% | 0.0 | - |
| 10 | 69 | 114.2 / 283.5 / 294.1 | 0 | 0 | 100% | 126 MiB | 18% | 0.0 | - |
| 50 | 59 | 728.1 / 1551.3 / 1907.7 | 0 | 0 | 99% | 139 MiB | 23% | 0.0 | - |

### console-frame

The console alone, on one core: its sign-in page, for which it asks nobody.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 190 | 3.8 / 7.3 / 44.5 | 0 | 0 | 101% | 66 MiB | 5% | 0.1 | - |
| 10 | 199 | 39.0 / 90.5 / 107.4 | 0 | 0 | 100% | 74 MiB | 5% | 0.1 | - |
| 50 | 189 | 270.1 / 311.7 / 362.9 | 0 | 0 | 100% | 83 MiB | 5% | 0.1 | - |

### console-page

A whole page of a team, as a browser gets it. For this one the console asks the control plane three times.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 23 | 36.5 / 97.9 / 102.4 | 0 | 0 | 66% | 91 MiB | 13% | 0.1 | - |
| 10 | 22 | 411.2 / 783.1 / 943.4 | 0 | 0 | 54% | 122 MiB | 31% | 0.0 | - |
| 50 | 27 | 1745.6 / 2729.2 / 3031.2 | 0 | 0 | 59% | 150 MiB | 20% | 0.1 | - |

### add-traces

Deliveries of 100 traces to their database.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 22 | 43.5 / 50.7 / 104.9 | 0 | 0 | 48% | 256 MiB | 48% | 0.0 | working 88% |
| 2 | 47 | 40.4 / 54.1 / 61.0 | 0 | 0 | 100% | 268 MiB | 100% | 0.0 | working 97% |
| 4 | 43 | 94.9 / 109.1 / 158.9 | 0 | 0 | 101% | 288 MiB | 101% | 0.0 | working 91% |
