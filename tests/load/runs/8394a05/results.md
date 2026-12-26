# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `8394a05` on Linux 7.0.0-56-generic, 16 logical cores, Docker with 14.9 GB. Each step lasted 10 seconds, `one-minute` a minute, `long-answers` 30, `ten-minutes` ten minutes. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores, portal 1 cores, embedder 2 cores, mcp-gateway 1 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.2 / 2.8 / 3.6 | 0 | 0 | 2% | 11 MiB | 6% | 0.1 | - |
| 500 | 1,400 | 0.9 / 3.2 / 5.1 | 0 | 0 | 12% | 56 MiB | 5% | 0.7 | - |
| 1000 | 2,727 | 1.0 / 4.5 / 13.7 | 0 | 0 | 22% | 106 MiB | 5% | 1.4 | - |
| 2000 | 5,402 | 1.4 / 7.9 / 17.1 | 0 | 0 | 42% | 198 MiB | 6% | 2.8 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.5 / 4.9 / 6.5 | 0 | 0 | 7% | 45 MiB | 7% | 0.1 | - |
| 500 | 1,365 | 3.0 / 10.8 / 17.6 | 0 | 0 | 51% | 117 MiB | 22% | 0.8 | - |
| 1000 | 2,364 | 66.9 / 140.2 / 170.3 | 0 | 0 | 87% | 196 MiB | 36% | 1.4 | - |
| 2000 | 2,129 | 96.4 / 688.6 / 810.8 | 7602 | 0 | 86% | 325 MiB | 30% | 1.2 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 2.7 / 7.2 / 10.9 | 0 | 0 | 5% | 141 MiB | 8% | 0.0 | - |
| 500 | 1,372 | 2.3 / 8.2 / 13.3 | 0 | 0 | 41% | 147 MiB | 21% | 0.5 | - |
| 1000 | 2,468 | 49.8 / 117.2 / 138.3 | 0 | 0 | 68% | 215 MiB | 38% | 0.9 | - |
| 2000 | 2,239 | 513.3 / 877.1 / 1513.0 | 1056 | 0 | 101% | 367 MiB | 31% | 0.6 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.9 / 4.9 / 5.7 | 0 | 0 | 5% | 35 MiB | 7% | 0.1 | - |
| 500 | 1,370 | 2.8 / 7.8 / 12.0 | 0 | 0 | 31% | 77 MiB | 22% | 0.8 | - |
| 1000 | 1,639 | 4.8 / 26.8 / 42.9 | 4004 | 0 | 41% | 91 MiB | 30% | 1.0 | - |
| 2000 | 1,632 | 4.9 / 36.7 / 60.0 | 13785 | 0 | 46% | 98 MiB | 27% | 1.5 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.0 / 5.7 / 7.3 | 0 | 0 | 5% | 90 MiB | 7% | 0.1 | - |

### with-copies

The same, and another model gets a copy of every request. Do the callers notice it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 2.9 / 5.0 / 6.3 | 0 | 0 | 7% | 61 MiB | 9% | 0.1 | - |
| 500 | 1,350 | 3.6 / 22.7 / 137.0 | 0 | 0 | 43% | 102 MiB | 37% | 0.9 | - |

### ten-minutes

Does the memory of any part grow while the load stays the same?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.2 / 5.1 / 6.2 | 0 | 0 | 5% | 86 MiB | 8% | 0.1 | - |

### long-answers

Answers of 20 seconds, 50 words a second. Do open streams fill a gateway, or new requests?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 2 | 3.5 / 4.7 / 6.8 | 0 | 0 | 10% | 70 MiB | 7% | 0.1 | - |
| 500 | 17 | 2.7 / 3.6 / 4.2 | 0 | 0 | 33% | 135 MiB | 6% | 0.5 | - |
| 1000 | 34 | 2.9 / 16.7 / 38.6 | 0 | 0 | 62% | 203 MiB | 6% | 0.8 | - |

### cache-hits

One question that everybody asks. The gateway has its answer already, and asks no provider.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,362 | 0.6 / 0.8 / 1.1 | 0 | 0 | 29% | 89 MiB | 23% | 0.4 | - |
| 50 | 4,949 | 9.3 / 14.8 / 19.3 | 0 | 0 | 88% | 98 MiB | 67% | 1.6 | - |
| 500 | 3,838 | 80.2 / 454.6 / 557.9 | 0 | 0 | 70% | 180 MiB | 38% | 1.3 | - |

### cache-new-questions

The dearest case of the cache: every question is new but like the others, so our small models read them all.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 3 | 37.1 / 49.4 / 51.7 | 0 | 0 | 22% | 802 MiB | 7% | 0.0 | - |
| 10 | 27 | 26.3 / 44.6 / 50.8 | 0 | 0 | 39% | 793 MiB | 7% | 0.0 | - |
| 50 | 135 | 4.4 / 36.7 / 51.5 | 0 | 0 | 79% | 812 MiB | 18% | 0.1 | - |
| 200 | 538 | 5.7 / 40.5 / 67.4 | 0 | 0 | 71% | 817 MiB | 86% | 0.4 | - |

### tools

Calls of a tool, through the proxy and the gateway for tools.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 866 | 1.0 / 1.4 / 2.0 | 0 | 0 | 63% | 35 MiB | 15% | 0.2 | - |
| 10 | 1,886 | 2.3 / 49.6 / 55.3 | 0 | 0 | 101% | 41 MiB | 29% | 0.5 | - |
| 50 | 1,810 | 15.0 / 71.5 / 77.3 | 0 | 0 | 102% | 46 MiB | 27% | 0.5 | - |
| 200 | 1,744 | 107.0 / 179.4 / 195.9 | 0 | 0 | 101% | 71 MiB | 27% | 0.5 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 96 | 7.4 / 13.3 / 73.8 | 0 | 0 | 99% | 161 MiB | 8% | 1.0 | - |
| 4 | 106 | 17.8 / 84.7 / 97.8 | 0 | 0 | 101% | 163 MiB | 9% | 1.1 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 706 | 0.6 / 0.8 / 49.8 | 0 | 0 | 101% | 166 MiB | 5% | 0.2 | - |
| 10 | 818 | 5.2 / 57.3 / 82.1 | 0 | 0 | 100% | 155 MiB | 5% | 0.3 | - |
| 50 | 750 | 76.7 / 157.0 / 263.5 | 0 | 0 | 100% | 156 MiB | 5% | 0.2 | - |
| 200 | 640 | 273.1 / 520.0 / 668.3 | 0 | 0 | 99% | 169 MiB | 5% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 210 | 2.6 / 4.3 / 43.1 | 0 | 0 | 100% | 156 MiB | 12% | 0.1 | - |
| 10 | 252 | 18.4 / 90.8 / 96.1 | 0 | 0 | 100% | 165 MiB | 15% | 0.1 | - |
| 50 | 243 | 192.2 / 394.0 / 407.9 | 0 | 0 | 102% | 165 MiB | 17% | 0.1 | - |
| 200 | 228 | 761.3 / 1701.7 / 1901.5 | 0 | 132 | 102% | 169 MiB | 16% | 0.1 | - |

### console-api

How often can the numbers of a team's Overview be read, with a month of data of 40 busy teams?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 67 | 11.5 / 28.0 / 82.7 | 0 | 0 | 101% | 172 MiB | 23% | 0.0 | - |
| 10 | 77 | 107.1 / 215.3 / 293.1 | 0 | 0 | 100% | 173 MiB | 33% | 0.1 | - |
| 50 | 73 | 622.9 / 1286.3 / 1794.4 | 0 | 0 | 99% | 186 MiB | 34% | 0.0 | - |

### console-api-month

The slowest page: a month of all teams together.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4 | 269.9 / 307.9 / 365.1 | 0 | 0 | 9% | 177 MiB | 52% | 0.0 | - |
| 10 | 5 | 1895.8 / 2372.7 / 2451.8 | 0 | 0 | 13% | 178 MiB | 99% | 0.0 | - |
| 50 | 4 | 11451.4 / 13093.5 / 13381.0 | 0 | 0 | 14% | 191 MiB | 99% | 0.0 | - |

### console-api-traces

The newest errors among 200,000 requests of the last day.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 41 | 22.0 / 24.5 / 83.2 | 0 | 0 | 70% | 189 MiB | 36% | 0.0 | - |
| 10 | 59 | 171.8 / 276.4 / 395.1 | 0 | 0 | 100% | 188 MiB | 74% | 0.0 | - |
| 50 | 53 | 821.5 / 1596.1 / 1959.7 | 0 | 0 | 100% | 188 MiB | 73% | 0.0 | - |

### console-frame

The console alone, on one core: its sign-in page, for which it asks nobody.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 178 | 4.1 / 8.8 / 46.0 | 0 | 0 | 99% | 72 MiB | 5% | 0.1 | - |
| 10 | 174 | 50.2 / 100.0 / 124.4 | 0 | 0 | 101% | 78 MiB | 5% | 0.1 | - |
| 50 | 180 | 282.6 / 345.8 / 362.8 | 0 | 0 | 99% | 85 MiB | 5% | 0.1 | - |

### console-page

A whole page of a team, as a browser gets it. For this one the console asks the control plane three times.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 22 | 37.6 / 98.5 / 115.5 | 0 | 0 | 70% | 103 MiB | 14% | 0.1 | - |
| 10 | 21 | 428.1 / 729.5 / 876.0 | 0 | 0 | 60% | 122 MiB | 32% | 0.0 | - |
| 50 | 25 | 1854.9 / 2738.6 / 3490.4 | 0 | 0 | 69% | 162 MiB | 23% | 0.0 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,688 | 0.2 / 0.3 / 0.4 | 0 | 0 | 46% | 395 MiB | 46% | 0.3 | working 100% |
| 8 | 8,741 | 0.3 / 0.3 / 1.2 | 0 | 0 | 101% | 410 MiB | 101% | 0.7 | working 100% |
| 32 | 7,317 | 0.7 / 2.1 / 85.2 | 0 | 0 | 100% | 452 MiB | 100% | 0.6 | working 100% |
| 80 | 6,377 | 1.8 / 87.9 / 91.0 | 0 | 0 | 99% | 544 MiB | 99% | 0.6 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,880 | 0.2 / 0.3 / 0.4 | 0 | 0 | 45% | 393 MiB | 45% | 0.3 | working 100% |
| 8 | 9,157 | 0.3 / 0.3 / 1.1 | 0 | 0 | 102% | 406 MiB | 102% | 0.8 | working 100% |
| 32 | 7,808 | 0.6 / 1.8 / 84.9 | 0 | 0 | 101% | 453 MiB | 101% | 0.7 | working 100% |
| 80 | 6,791 | 1.6 / 87.4 / 90.6 | 0 | 0 | 99% | 543 MiB | 99% | 0.7 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 11,063 | 0.1 / 0.1 / 0.2 | 0 | 0 | 49% | 392 MiB | 49% | 0.2 | working 100% |
| 8 | 17,014 | 0.1 / 0.2 / 0.4 | 0 | 0 | 100% | 406 MiB | 100% | 0.5 | working 100% |
| 32 | 13,078 | 0.3 / 0.9 / 86.0 | 0 | 0 | 98% | 454 MiB | 98% | 0.4 | working 100% |
| 80 | 11,365 | 0.8 / 85.4 / 89.5 | 0 | 0 | 98% | 542 MiB | 98% | 0.4 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,258 | 0.8 / 1.1 / 1.6 | 0 | 0 | 42% | 393 MiB | 42% | 0.1 | working 78% |
| 8 | 3,746 | 0.7 / 6.2 / 59.5 | 0 | 0 | 101% | 417 MiB | 101% | 0.4 | working 51% |
| 32 | 2,180 | 6.3 / 70.1 / 79.2 | 0 | 0 | 99% | 484 MiB | 99% | 0.3 | LWLock WALWrite 64% |
| 80 | 1,844 | 8.5 / 97.9 / 105.4 | 0 | 0 | 98% | 612 MiB | 98% | 0.3 | LWLock BufferContent 35% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,102 | 0.4 / 0.6 / 0.9 | 0 | 0 | 36% | 396 MiB | 36% | 0.1 | working 53% |
| 8 | 820 | 4.1 / 26.0 / 31.1 | 0 | 0 | 27% | 414 MiB | 27% | 0.1 | Lock advisory 87% |
| 32 | 470 | 60.3 / 123.0 / 140.4 | 0 | 0 | 26% | 477 MiB | 26% | 0.1 | Lock advisory 96% |
| 80 | 1,722 | 44.7 / 49.4 / 59.6 | 0 | 0 | 60% | 606 MiB | 60% | 0.2 | Lock advisory 98% |

### add-usage

Deliveries of 500 usage records to the ledger, from several ingesters at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 75 | 11.7 / 20.5 / 24.2 | 0 | 0 | 47% | 411 MiB | 47% | 0.0 | working 88% |
| 2 | 69 | 20.1 / 92.4 / 192.8 | 0 | 0 | 51% | 443 MiB | 51% | 0.0 | working 44% |
| 4 | 36 | 62.9 / 321.7 / 776.8 | 0 | 0 | 42% | 441 MiB | 42% | 0.0 | Lock transactionid 51% |

### add-traces

Deliveries of 100 traces to their database.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 25 | 39.3 / 43.5 / 55.8 | 0 | 0 | 55% | 430 MiB | 55% | 0.0 | working 94% |
| 2 | 45 | 41.5 / 55.6 / 62.5 | 0 | 0 | 100% | 441 MiB | 100% | 0.0 | working 97% |
| 4 | 41 | 97.3 / 134.5 / 174.3 | 0 | 0 | 102% | 474 MiB | 102% | 0.0 | working 91% |
