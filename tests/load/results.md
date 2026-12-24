# Load test results

The newest numbers of every test, from the [two last runs](runs/README.md). What they mean: [README](README.md).

Commit `ec6d862` for the tests with the gateway and the mock provider, and `2029dc5` for the others and `ten-minutes`: between the two only the gateway has changed. Both on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds, `one-minute` a minute and `ten-minutes` ten. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores. The PC had little memory, so each test got a fresh copy of the platform.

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

### ten-minutes

Does the memory of any part grow while the load stays the same?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.1 / 5.2 / 91.0 | 0 | 0 | 5% | 39 MiB | 6% | 0.1 | - |

### settings

How quickly do gateways get settings with 400 teams and 10,000 keys after a change?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 99 | 7.1 / 33.0 / 63.0 | 0 | 0 | 100% | 104 MiB | 7% | 0.6 | - |
| 4 | 96 | 19.8 / 94.4 / 100.8 | 0 | 0 | 98% | 93 MiB | 7% | 0.8 | - |

### control-frame

What does our frame around each request cost, without any work inside?

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 702 | 0.6 / 0.9 / 47.6 | 0 | 0 | 100% | 102 MiB | 3% | 0.2 | - |
| 10 | 788 | 5.3 / 56.9 / 86.1 | 0 | 0 | 97% | 89 MiB | 4% | 0.3 | - |
| 50 | 737 | 77.8 / 112.7 / 196.3 | 0 | 0 | 100% | 103 MiB | 4% | 0.3 | - |
| 200 | 698 | 277.7 / 415.7 / 577.2 | 0 | 0 | 98% | 108 MiB | 4% | 0.2 | - |

### control-database

The same, with one database query inside.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 134 | 4.2 / 40.0 / 50.6 | 0 | 0 | 99% | 94 MiB | 11% | 0.1 | - |
| 10 | 165 | 75.8 / 106.8 / 189.3 | 0 | 0 | 99% | 85 MiB | 11% | 0.1 | - |
| 50 | 150 | 296.1 / 593.8 / 607.9 | 0 | 0 | 100% | 90 MiB | 12% | 0.1 | - |
| 200 | 110 | 1192.2 / 1669.6 / 2014.1 | 0 | 478 | 98% | 116 MiB | 13% | 0.1 | - |

### team-page

A team reads its own keys, chosen by the row rules.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,351 | 0.4 / 0.6 / 0.7 | 0 | 0 | 36% | 106 MiB | 36% | 0.3 | working 100% |
| 8 | 5,280 | 0.5 / 0.7 / 62.8 | 0 | 0 | 104% | 121 MiB | 104% | 1.0 | working 100% |
| 32 | 6,035 | 0.9 / 79.1 / 84.1 | 0 | 0 | 104% | 165 MiB | 104% | 0.8 | working 100% |
| 80 | 5,491 | 1.9 / 88.1 / 93.0 | 0 | 0 | 105% | 251 MiB | 105% | 0.8 | working 100% |

### team-page-without-rules

The same page without row rules. The difference is what the second lock costs.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2,290 | 0.4 / 0.6 / 0.7 | 0 | 0 | 36% | 102 MiB | 36% | 0.3 | working 100% |
| 8 | 5,293 | 0.5 / 0.7 / 61.2 | 0 | 0 | 102% | 118 MiB | 102% | 1.1 | working 100% |
| 32 | 6,290 | 0.9 / 76.4 / 83.6 | 0 | 0 | 103% | 160 MiB | 103% | 0.9 | working 100% |
| 80 | 5,844 | 1.9 / 87.8 / 91.7 | 0 | 0 | 105% | 248 MiB | 105% | 0.8 | working 100% |

### key-lookup

Finding one key among 10,000.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 6,403 | 0.1 / 0.2 / 0.3 | 0 | 0 | 40% | 105 MiB | 40% | 0.3 | working 100% |
| 8 | 13,685 | 0.2 / 0.2 / 0.4 | 0 | 0 | 102% | 119 MiB | 102% | 0.7 | working 100% |
| 32 | 14,640 | 0.3 / 0.8 / 85.3 | 0 | 0 | 105% | 158 MiB | 105% | 0.6 | working 100% |
| 80 | 13,120 | 0.6 / 84.6 / 89.0 | 0 | 0 | 105% | 243 MiB | 105% | 0.6 | working 100% |

### audit-many-teams

Audit entries of 400 teams at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 505 | 1.9 / 2.5 / 2.9 | 0 | 0 | 20% | 90 MiB | 20% | 0.1 | working 56% |
| 8 | 2,774 | 2.5 / 3.9 / 13.9 | 0 | 0 | 100% | 119 MiB | 100% | 0.5 | LWLock WALWrite 68% |
| 32 | 2,282 | 3.8 / 78.3 / 82.0 | 0 | 0 | 102% | 191 MiB | 102% | 0.4 | LWLock WALWrite 74% |
| 80 | 2,043 | 8.0 / 93.3 / 100.1 | 0 | 0 | 101% | 324 MiB | 101% | 0.4 | LWLock WALWrite 73% |

### audit-one-team

Audit entries of a single team, which must wait for each other.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 424 | 2.3 / 3.4 / 3.9 | 0 | 0 | 24% | 107 MiB | 24% | 0.1 | IO WalSync 56% |
| 8 | 421 | 14.8 / 29.1 / 31.2 | 0 | 0 | 31% | 126 MiB | 31% | 0.1 | Lock advisory 88% |
| 32 | 620 | 50.5 / 57.8 / 64.1 | 0 | 0 | 26% | 191 MiB | 26% | 0.1 | Lock advisory 96% |
| 80 | 592 | 129.5 / 141.7 / 202.0 | 0 | 0 | 25% | 315 MiB | 25% | 0.1 | Lock advisory 98% |

### add-usage

Deliveries of 500 usage records to the ledger, from several ingesters at once.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 60 | 14.4 / 27.1 / 45.8 | 0 | 0 | 46% | 185 MiB | 46% | 0.0 | working 50% |
| 2 | 116 | 15.8 / 23.5 / 44.7 | 0 | 0 | 85% | 224 MiB | 85% | 0.0 | working 78% |
| 4 | 46 | 57.8 / 257.0 / 411.1 | 0 | 0 | 73% | 231 MiB | 73% | 0.0 | Lock transactionid 39% |

### add-traces

Deliveries of 100 traces to their database.

| Callers | Per second | Time p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 19 | 52.6 / 57.7 / 79.5 | 0 | 0 | 50% | 152 MiB | 50% | 0.0 | working 94% |
| 2 | 25 | 74.3 / 118.3 / 130.5 | 0 | 0 | 62% | 221 MiB | 62% | 0.0 | working 75% |
| 4 | 25 | 88.2 / 499.5 / 943.0 | 0 | 0 | 77% | 247 MiB | 77% | 0.0 | working 43% |
