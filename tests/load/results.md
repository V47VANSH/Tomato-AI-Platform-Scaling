# Load test results

The newest numbers of every test, from two [runs](runs/README.md): only what has changed is measured again. What they mean: [README](README.md).

**Do not compare the two parts with each other.** The first was measured on Ubuntu, the second on Windows, on the same PC. There Docker runs in a virtual machine, and near a limit everything is slower.

## On Ubuntu, with the console

Commit `f37e1a3` on Linux 7.0.0-56-generic, 16 logical cores, Docker with 14.9 GB. Each step lasted 10 seconds, `one-minute` a minute. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores, portal 1 cores.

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

## On Windows, before the console

Not measured again, because the parts behind these tests have not changed since. The exception is `ten-minutes`, which looks for memory that grows: two tests of the gateway look for it at every change. Commit `2029dc5` on Windows 11, 16 logical cores, Docker with 7.4 GB. Each step lasted 10 seconds, `one-minute` a minute and `ten-minutes` ten. Limits: gateway-alone 2 cores, gateway-1 2 cores, gateway-2 2 cores, proxy 2 cores, mock-provider 4 cores, control-plane 0.5 cores, postgres 2 cores, redis 1 cores, ingester 1 cores. The PC had little memory, so the run was done in parts, each with a fresh copy of the platform.

### ten-minutes

Does the memory of any part grow while the load stays the same?

| Callers | Per second | Delay p50 / p95 / p99, ms | Refused | Failed | CPU, of its limit | Memory | Postgres CPU | Load tool, cores | Postgres waits for |
|---|---|---|---|---|---|---|---|---|---|
| 50 | 138 | 3.1 / 5.2 / 91.0 | 0 | 0 | 5% | 39 MiB | 6% | 0.1 | - |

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
