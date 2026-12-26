# Load test results

Written by `run.py`. What they mean: [README](../../README.md).

Commit `28e868b` on Linux 7.0.0-56-generic, 16 logical cores, Docker with 14.9 GB. Each step lasted 10 seconds, `one-minute` a minute, `long-answers` 30, `ten-minutes` ten minutes. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores, portal 1 cores, embedder 2 cores, mcp-gateway 1 cores.

### mock-stream

How many streams can the mock provider hold? The gateway can never be measured beyond this.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 140 | 1.5 / 3.0 / 3.6 | 0 | 0 | 2% | 12 MiB | 6% | 0.1 | - |
| 500 | 1,400 | 1.0 / 3.0 / 4.3 | 0 | 0 | 13% | 56 MiB | 6% | 0.9 | - |
| 1000 | 2,705 | 1.0 / 5.0 / 22.6 | 0 | 0 | 22% | 103 MiB | 5% | 1.4 | - |
| 2000 | 5,411 | 1.2 / 5.8 / 10.4 | 0 | 0 | 40% | 198 MiB | 6% | 2.5 | - |

### gateway-stream

How many streams can one gateway pass on, if nothing but the hardware limits it?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 135 | 2.6 / 4.9 / 7.1 | 0 | 0 | 9% | 44 MiB | 10% | 0.1 | - |
| 500 | 1,352 | 2.3 / 8.1 / 17.7 | 0 | 0 | 51% | 117 MiB | 22% | 0.8 | - |
| 1000 | 2,456 | 40.9 / 125.0 / 193.8 | 0 | 0 | 88% | 196 MiB | 39% | 1.4 | - |
| 2000 | 2,149 | 168.1 / 726.5 / 776.0 | 5090 | 0 | 92% | 330 MiB | 37% | 1.2 | - |

### gateway-whole

The same for callers who want the answer in one piece, which the gateway collects for them.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 2.8 / 5.8 / 6.8 | 0 | 0 | 7% | 293 MiB | 10% | 0.1 | - |
| 500 | 1,356 | 2.3 / 9.5 / 13.3 | 0 | 0 | 40% | 140 MiB | 21% | 0.4 | - |
| 1000 | 2,539 | 21.3 / 86.5 / 156.7 | 0 | 0 | 66% | 210 MiB | 36% | 0.6 | - |
| 2000 | 2,661 | 422.0 / 690.0 / 740.9 | 0 | 0 | 100% | 360 MiB | 35% | 0.8 | - |

### two-gateways

The way callers go: through the proxy, to two gateways with their normal limits, all from one team.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 136 | 3.1 / 5.2 / 6.7 | 0 | 0 | 5% | 37 MiB | 8% | 0.1 | - |
| 500 | 1,372 | 2.7 / 11.9 / 28.3 | 0 | 0 | 32% | 77 MiB | 24% | 0.8 | - |
| 1000 | 1,633 | 4.2 / 28.6 / 49.9 | 4002 | 0 | 39% | 90 MiB | 26% | 1.2 | - |
| 2000 | 1,486 | 17.8 / 294.7 / 503.5 | 13837 | 0 | 42% | 98 MiB | 14% | 1.2 | - |

### one-minute

Our promise: 50 streams for a minute, the same way, with less than 50 ms of delay for 95 of 100.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.3 / 6.4 / 8.4 | 0 | 0 | 5% | 89 MiB | 9% | 0.1 | - |

### ten-minutes

Does the memory of any part grow while the load stays the same?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.1 / 5.2 / 6.8 | 0 | 0 | 6% | 64 MiB | 9% | 0.1 | - |

### long-answers

Answers of 20 seconds, 50 words a second. Do open streams fill a gateway, or new requests?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 2 | 3.7 / 4.7 / 5.1 | 0 | 0 | 9% | 71 MiB | 7% | 0.1 | - |
| 500 | 17 | 2.8 / 3.8 / 6.1 | 0 | 0 | 34% | 135 MiB | 7% | 0.5 | - |
| 1000 | 34 | 2.8 / 10.3 / 37.7 | 0 | 0 | 62% | 207 MiB | 6% | 0.7 | - |

### cache-hits

One question that everybody asks. The gateway has its answer already, and asks no provider.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,335 | 0.6 / 0.8 / 1.2 | 0 | 0 | 28% | 94 MiB | 22% | 0.4 | - |
| 50 | 6,496 | 6.2 / 12.1 / 21.3 | 0 | 0 | 99% | 128 MiB | 49% | 1.9 | - |
| 500 | 4,427 | 95.3 / 373.3 / 602.7 | 0 | 0 | 80% | 172 MiB | 53% | 1.6 | - |

### cache-new-questions

The dearest case of the cache: every question is new but like the others, so our small models read them all.

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2 | 35.4 / 40.2 / 50.0 | 0 | 0 | 7% | 873 MiB | 7% | 0.0 | - |
| 10 | 27 | 25.5 / 45.5 / 53.9 | 0 | 0 | 41% | 864 MiB | 7% | 0.0 | - |
| 50 | 136 | 3.9 / 35.9 / 51.8 | 0 | 0 | 81% | 876 MiB | 16% | 0.1 | - |
| 200 | 536 | 6.0 / 40.2 / 61.0 | 0 | 0 | 76% | 865 MiB | 88% | 0.4 | - |

### tools

Calls of a tool, through the proxy and the gateway for tools.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 898 | 1.0 / 1.3 / 1.8 | 0 | 0 | 62% | 34 MiB | 15% | 0.2 | - |
| 10 | 1,974 | 2.2 / 38.3 / 55.4 | 0 | 0 | 102% | 40 MiB | 28% | 0.5 | - |
| 50 | 1,875 | 14.5 / 70.5 / 75.9 | 0 | 0 | 102% | 46 MiB | 27% | 0.5 | - |
| 200 | 1,805 | 104.9 / 176.3 / 190.6 | 0 | 0 | 101% | 71 MiB | 27% | 0.5 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 98 | 7.5 / 12.6 / 71.2 | 0 | 0 | 99% | 153 MiB | 8% | 1.1 | - |
| 4 | 101 | 19.0 / 89.9 / 97.1 | 0 | 0 | 100% | 157 MiB | 7% | 1.1 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 686 | 0.6 / 0.8 / 49.7 | 0 | 0 | 102% | 146 MiB | 5% | 0.2 | - |
| 10 | 880 | 5.1 / 56.7 / 74.2 | 0 | 0 | 102% | 146 MiB | 5% | 0.3 | - |
| 50 | 727 | 77.3 / 107.7 / 277.2 | 0 | 0 | 99% | 146 MiB | 5% | 0.3 | - |
| 200 | 674 | 266.2 / 494.7 / 793.2 | 0 | 0 | 99% | 159 MiB | 5% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 203 | 2.6 / 5.7 / 44.0 | 0 | 0 | 102% | 154 MiB | 12% | 0.1 | - |
| 10 | 248 | 18.2 / 93.7 / 98.7 | 0 | 0 | 101% | 158 MiB | 14% | 0.1 | - |
| 50 | 241 | 192.1 / 392.8 / 399.6 | 0 | 0 | 100% | 146 MiB | 17% | 0.1 | - |
| 200 | 233 | 728.7 / 1705.4 / 1923.7 | 0 | 126 | 100% | 160 MiB | 14% | 0.1 | - |

### console-api

How often can the numbers of a team's Overview be read, with a month of data of 40 busy teams?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 69 | 11.6 / 25.1 / 80.6 | 0 | 0 | 101% | 157 MiB | 23% | 0.0 | - |
| 10 | 83 | 105.9 / 193.7 / 286.9 | 0 | 0 | 99% | 159 MiB | 32% | 0.1 | - |
| 50 | 74 | 601.3 / 1211.5 / 1759.0 | 0 | 0 | 99% | 172 MiB | 34% | 0.0 | - |

### console-api-month

The slowest page: a month of all teams together.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 5 | 202.0 / 254.0 / 285.7 | 0 | 0 | 10% | 163 MiB | 52% | 0.0 | - |
| 10 | 5 | 1891.6 / 2263.0 / 2354.2 | 0 | 0 | 19% | 165 MiB | 100% | 0.0 | - |
| 50 | 5 | 11441.5 / 13171.6 / 16268.1 | 0 | 0 | 21% | 177 MiB | 99% | 0.0 | - |

### console-api-traces

The newest errors among 200,000 requests of the last day.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 41 | 22.3 / 26.2 / 83.2 | 0 | 0 | 68% | 177 MiB | 38% | 0.0 | - |
| 10 | 58 | 172.6 / 295.9 / 367.1 | 0 | 0 | 101% | 182 MiB | 78% | 0.0 | - |
| 50 | 54 | 812.9 / 1386.7 / 1789.7 | 0 | 0 | 98% | 183 MiB | 74% | 0.0 | - |

### console-frame

The console alone, on one core: its sign-in page, for which it asks nobody.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 204 | 3.4 / 7.0 / 41.6 | 0 | 0 | 100% | 70 MiB | 5% | 0.1 | - |
| 10 | 205 | 36.7 / 88.9 / 105.2 | 0 | 0 | 100% | 75 MiB | 5% | 0.1 | - |
| 50 | 201 | 245.4 / 299.8 / 336.9 | 0 | 0 | 98% | 86 MiB | 5% | 0.1 | - |

### console-page

A whole page of a team, as a browser gets it. For this one the console asks the control plane three times.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 24 | 36.1 / 70.1 / 106.7 | 0 | 0 | 65% | 111 MiB | 15% | 0.1 | - |
| 10 | 22 | 414.6 / 701.7 / 778.9 | 0 | 0 | 61% | 130 MiB | 36% | 0.0 | - |
| 50 | 25 | 1925.3 / 2785.5 / 2977.2 | 0 | 0 | 64% | 156 MiB | 23% | 0.0 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,916 | 0.2 / 0.3 / 0.4 | 0 | 0 | 46% | 357 MiB | 46% | 0.3 | working 100% |
| 8 | 7,621 | 0.3 / 0.4 / 64.4 | 0 | 0 | 100% | 373 MiB | 100% | 0.7 | working 100% |
| 32 | 6,024 | 0.8 / 78.9 / 86.2 | 0 | 0 | 100% | 417 MiB | 100% | 0.6 | working 100% |
| 80 | 5,303 | 2.1 / 89.1 / 92.8 | 0 | 0 | 100% | 515 MiB | 100% | 0.6 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 5,107 | 0.2 / 0.2 / 0.3 | 0 | 0 | 46% | 356 MiB | 46% | 0.3 | working 100% |
| 8 | 8,837 | 0.2 / 0.4 / 1.2 | 0 | 0 | 102% | 370 MiB | 102% | 0.8 | working 100% |
| 32 | 6,222 | 0.8 / 77.6 / 85.7 | 0 | 0 | 99% | 415 MiB | 99% | 0.7 | working 100% |
| 80 | 5,626 | 2.0 / 88.5 / 91.5 | 0 | 0 | 99% | 509 MiB | 99% | 0.7 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 11,057 | 0.1 / 0.1 / 0.2 | 0 | 0 | 48% | 359 MiB | 48% | 0.2 | working 100% |
| 8 | 16,892 | 0.1 / 0.2 / 0.3 | 0 | 0 | 100% | 368 MiB | 100% | 0.5 | working 100% |
| 32 | 12,772 | 0.3 / 0.9 / 86.0 | 0 | 0 | 99% | 415 MiB | 99% | 0.4 | working 100% |
| 80 | 11,089 | 0.8 / 85.5 / 89.6 | 0 | 0 | 99% | 508 MiB | 99% | 0.4 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,259 | 0.8 / 1.1 / 1.6 | 0 | 0 | 42% | 357 MiB | 42% | 0.1 | working 80% |
| 8 | 2,280 | 1.0 / 6.4 / 72.2 | 0 | 0 | 100% | 378 MiB | 100% | 0.3 | working 72% |
| 32 | 2,171 | 5.9 / 70.8 / 79.0 | 0 | 0 | 100% | 444 MiB | 100% | 0.3 | LWLock WALWrite 70% |
| 80 | 1,876 | 8.3 / 97.3 / 103.3 | 0 | 0 | 99% | 576 MiB | 99% | 0.3 | LWLock BufferContent 45% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1,642 | 0.5 / 0.8 / 5.5 | 0 | 0 | 27% | 363 MiB | 27% | 0.1 | working 57% |
| 8 | 519 | 12.1 / 30.4 / 47.0 | 0 | 0 | 23% | 379 MiB | 23% | 0.1 | Lock advisory 87% |
| 32 | 1,900 | 16.6 / 18.4 / 20.7 | 0 | 0 | 59% | 442 MiB | 59% | 0.2 | Lock advisory 96% |
| 80 | 1,730 | 44.9 / 48.5 / 57.4 | 0 | 0 | 60% | 575 MiB | 60% | 0.2 | Lock advisory 98% |

### add-usage

Deliveries of 500 usage records to the ledger, from several ingesters at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 55 | 17.3 / 22.6 / 60.5 | 0 | 0 | 38% | 371 MiB | 38% | 0.0 | working 64% |
| 2 | 116 | 15.6 / 27.1 / 44.2 | 0 | 0 | 68% | 402 MiB | 68% | 0.0 | working 61% |
| 4 | 43 | 59.7 / 277.3 / 449.6 | 0 | 0 | 60% | 405 MiB | 60% | 0.0 | Lock transactionid 51% |

### add-traces

Deliveries of 100 traces to their database.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 24 | 40.9 / 47.0 / 53.2 | 0 | 0 | 56% | 398 MiB | 56% | 0.0 | working 94% |
| 2 | 46 | 41.2 / 59.2 / 68.2 | 0 | 0 | 100% | 401 MiB | 100% | 0.0 | working 90% |
| 4 | 43 | 94.5 / 114.9 / 179.8 | 0 | 0 | 100% | 436 MiB | 100% | 0.0 | working 95% |
