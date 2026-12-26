# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `82e24c6` on Linux 7.0.0-56-generic, 16 logical cores, Docker with 14.9 GB. Each step lasted 10 seconds, `one-minute` a minute, `long-answers` 30, `ten-minutes` ten minutes. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores, portal 1 cores, embedder 2 cores, mcp-gateway 1 cores.

**Stopped at `team-page`**: with 80 callers Postgres had no connection left for them. The tests after it are missing here.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.1 / 2.6 / 3.3 | 0 | 0 | 2% | 12 MiB | 5% | 0.1 | - |
| 500 | 1,388 | 1.0 / 3.2 / 8.5 | 0 | 0 | 13% | 54 MiB | 6% | 0.8 | - |
| 1000 | 2,758 | 1.0 / 4.6 / 8.4 | 0 | 0 | 21% | 104 MiB | 5% | 1.4 | - |
| 2000 | 5,400 | 1.2 / 8.6 / 19.8 | 0 | 0 | 41% | 206 MiB | 6% | 2.5 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.5 / 6.4 / 8.1 | 0 | 0 | 8% | 50 MiB | 8% | 0.1 | - |
| 500 | 1,367 | 2.9 / 10.5 / 14.6 | 0 | 0 | 50% | 118 MiB | 20% | 0.8 | - |
| 1000 | 2,347 | 64.8 / 142.9 / 170.1 | 0 | 0 | 86% | 195 MiB | 37% | 1.2 | - |
| 2000 | 2,065 | 143.5 / 727.4 / 810.5 | 6020 | 0 | 90% | 309 MiB | 37% | 1.4 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 2.3 / 4.5 / 5.6 | 0 | 0 | 7% | 212 MiB | 8% | 0.1 | - |
| 500 | 1,358 | 2.7 / 16.1 / 26.4 | 0 | 0 | 39% | 154 MiB | 22% | 0.4 | - |
| 1000 | 2,428 | 17.8 / 106.6 / 556.8 | 117 | 0 | 66% | 224 MiB | 33% | 0.7 | - |
| 2000 | 1,997 | 628.9 / 1648.1 / 2216.1 | 0 | 0 | 98% | 372 MiB | 29% | 0.5 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 136 | 3.0 / 7.4 / 14.2 | 0 | 0 | 5% | 33 MiB | 9% | 0.1 | - |
| 500 | 1,355 | 2.5 / 11.7 / 24.0 | 0 | 0 | 32% | 78 MiB | 25% | 0.8 | - |
| 1000 | 1,636 | 5.3 / 31.4 / 55.6 | 4002 | 0 | 38% | 90 MiB | 30% | 1.0 | - |
| 2000 | 1,624 | 7.2 / 47.8 / 68.8 | 14001 | 0 | 45% | 95 MiB | 28% | 1.5 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.5 / 5.7 / 7.3 | 0 | 0 | 5% | 68 MiB | 8% | 0.1 | - |

### ten-minutes

Does the memory of any part grow while the load stays the same?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.2 / 5.3 / 7.2 | 0 | 0 | 6% | 61 MiB | 9% | 0.1 | - |

### long-answers

Answers of 20 seconds, 50 words a second. Do open streams fill a gateway, or new requests?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 2 | 3.7 / 4.6 / 5.0 | 0 | 0 | 9% | 73 MiB | 7% | 0.1 | - |
| 500 | 17 | 2.7 / 3.6 / 5.2 | 0 | 0 | 34% | 135 MiB | 6% | 0.4 | - |
| 1000 | 34 | 2.7 / 9.3 / 33.3 | 0 | 0 | 62% | 204 MiB | 6% | 0.8 | - |

### cache-hits

One question that everybody asks. The gateway has its answer already, and asks no provider.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,356 | 0.6 / 0.8 / 1.1 | 0 | 0 | 30% | 94 MiB | 24% | 0.4 | - |
| 50 | 4,328 | 8.7 / 18.9 / 60.8 | 0 | 0 | 63% | 121 MiB | 48% | 1.3 | - |
| 500 | 3,818 | 104.7 / 318.8 / 421.8 | 0 | 0 | 87% | 154 MiB | 56% | 1.6 | - |

### cache-new-questions

The dearest case of the cache: every question is new but like the others, so our small models read them all.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2 | 37.8 / 60.9 / 64.5 | 0 | 0 | 6% | 890 MiB | 7% | 0.0 | - |
| 10 | 27 | 3.4 / 45.1 / 54.3 | 0 | 0 | 33% | 891 MiB | 8% | 0.0 | - |
| 50 | 135 | 3.9 / 36.9 / 52.7 | 0 | 0 | 81% | 892 MiB | 16% | 0.1 | - |
| 200 | 540 | 5.9 / 37.8 / 55.7 | 0 | 0 | 71% | 892 MiB | 91% | 0.4 | - |

### tools

Calls of a tool, through the proxy and the gateway for tools.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 888 | 1.0 / 1.4 / 1.9 | 0 | 0 | 61% | 31 MiB | 15% | 0.2 | - |
| 10 | 1,983 | 2.2 / 32.8 / 55.2 | 0 | 0 | 103% | 37 MiB | 26% | 0.5 | - |
| 50 | 1,880 | 14.2 / 70.6 / 76.1 | 0 | 0 | 102% | 43 MiB | 29% | 0.5 | - |
| 200 | 1,817 | 104.6 / 177.8 / 192.5 | 0 | 0 | 103% | 68 MiB | 27% | 0.5 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 102 | 7.6 / 12.2 / 15.5 | 0 | 0 | 97% | 146 MiB | 8% | 1.1 | - |
| 4 | 104 | 18.3 / 90.2 / 96.0 | 0 | 0 | 101% | 147 MiB | 8% | 1.1 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 700 | 0.6 / 0.8 / 49.7 | 0 | 0 | 99% | 146 MiB | 5% | 0.2 | - |
| 10 | 881 | 5.1 / 56.8 / 80.2 | 0 | 0 | 101% | 147 MiB | 5% | 0.3 | - |
| 50 | 775 | 75.8 / 106.2 / 212.4 | 0 | 0 | 100% | 155 MiB | 5% | 0.2 | - |
| 200 | 655 | 269.6 / 506.9 / 511.7 | 0 | 0 | 101% | 159 MiB | 5% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 209 | 2.6 / 4.6 / 43.7 | 0 | 0 | 102% | 158 MiB | 13% | 0.1 | - |
| 10 | 241 | 19.3 / 94.2 / 96.3 | 0 | 0 | 99% | 146 MiB | 14% | 0.1 | - |
| 50 | 243 | 191.3 / 392.3 / 500.3 | 0 | 0 | 100% | 147 MiB | 16% | 0.1 | - |
| 200 | 242 | 785.0 / 1306.6 / 1702.2 | 0 | 25 | 99% | 161 MiB | 15% | 0.1 | - |

### console-api

How often can the numbers of a team's Overview be read, with a month of data of 40 busy teams?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 68 | 11.8 / 25.7 / 82.9 | 0 | 0 | 101% | 163 MiB | 25% | 0.0 | - |
| 10 | 74 | 108.7 / 214.6 / 289.1 | 0 | 0 | 98% | 155 MiB | 36% | 0.0 | - |
| 50 | 66 | 697.4 / 1297.2 / 1608.3 | 0 | 0 | 99% | 168 MiB | 43% | 0.0 | - |

### console-api-month

The slowest page: a month of all teams together.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4 | 233.2 / 253.6 / 341.5 | 0 | 0 | 9% | 163 MiB | 53% | 0.0 | - |
| 10 | 5 | 1812.3 / 2258.1 / 2525.5 | 0 | 0 | 14% | 173 MiB | 98% | 0.0 | - |
| 50 | 4 | 11100.7 / 13172.8 / 13243.6 | 0 | 0 | 15% | 179 MiB | 98% | 0.0 | - |

### console-api-traces

The newest errors among 200,000 requests of the last day.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 41 | 22.3 / 27.6 / 83.1 | 0 | 0 | 69% | 167 MiB | 37% | 0.0 | - |
| 10 | 56 | 173.8 / 298.1 / 399.8 | 0 | 0 | 100% | 181 MiB | 49% | 0.0 | - |
| 50 | 54 | 873.6 / 1491.8 / 1927.1 | 0 | 0 | 100% | 181 MiB | 68% | 0.1 | - |

### console-frame

The console alone, on one core: its sign-in page, for which it asks nobody.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 202 | 3.4 / 6.6 / 44.7 | 0 | 0 | 100% | 71 MiB | 5% | 0.1 | - |
| 10 | 212 | 37.0 / 90.0 / 99.4 | 0 | 0 | 99% | 79 MiB | 4% | 0.1 | - |
| 50 | 209 | 233.4 / 293.9 / 308.6 | 0 | 0 | 101% | 93 MiB | 5% | 0.1 | - |

### console-page

A whole page of a team, as a browser gets it. For this one the console asks the control plane three times.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 23 | 36.2 / 98.3 / 103.7 | 0 | 0 | 57% | 107 MiB | 16% | 0.1 | - |
| 10 | 23 | 409.0 / 664.0 / 741.9 | 0 | 0 | 56% | 136 MiB | 35% | 0.0 | - |
| 50 | 25 | 1770.1 / 2846.3 / 3112.2 | 0 | 0 | 55% | 200 MiB | 20% | 0.1 | - |
