# How it grows, and what breaks first

**Version:** 1

Four charts from test runs that are kept in this repository. Every number in them can be found in a file: a [program](../scripts/draw_charts.py) reads the runs and draws the charts, and the pipeline checks that they agree.

| Question | Short answer |
|---|---|
| [How far does it go today?](#more-callers-on-the-same-gateways) | One gateway with 2 cores answers 1,365 requests a second with 11 ms of delay. The launch needs 17 |
| [What happens when more come?](#gateways-come-and-go-by-themselves) | Kubernetes adds gateways by itself, and no answer is lost |
| [What breaks first?](#what-breaks-first) | The quota of a free provider account, then the disk for traces. Our own code much later |
| [How does each part grow?](#each-part-alone) | Most parts are full when their CPU is. Two have to wait for a lock |

## More callers on the same gateways

![Four small charts for 50 to 2,000 callers at once: answers a second, added delay, CPU, and the share that is told to come back](charts/growth.svg)

- **Up to 500 callers everything grows evenly.** Ten times as many callers get ten times as many answers, and the delay goes from 5 to 11 ms.
- **At 1,000 the CPU is nearly full** (blue). Then more callers bring no more answers, only more waiting: 140 ms, and 689 ms at 2,000.
- **So a gateway accepts only as much as stays fast** (orange). Whoever comes on top is told at once to try again in a second, and may then be lucky with another gateway. Of those who are accepted, 95 of 100 wait less than 37 ms longer, even with 2,000 callers ([decision 35](decisions/0035-a-gateway-accepts-what-stays-fast-v1.md)).

## Gateways come and go by themselves

![Four lines over time, one above the other: callers, gateways that are ready, answers a second, and added delay](charts/autoscaling.svg)

A wave of callers in a cluster on one computer, with gateways of half the usual size, so that they are busy sooner. In 7 minutes it sent 431,000 requests:

| What had to hold | Measured |
|---|---|
| Copies are added, and leave again | From 2 to 8, and back to 2 |
| No answer is lost or cut off, also not while copies come and go | 0 of 430,847 |
| A limit of 100 requests a minute is exact with 2, 5 and 8 gateways | 100, 100, 100 and 100 answered of 300 each time |
| The ledger has each answer once | 431,247 rows for 431,247 answers |

- **A new gateway needs about a minute** from the first busy second: the cluster measures every 15 seconds, and only then starts it. Until then the two others carry the load, here with up to 120 ms of delay. That is why copies are added at 60% and not at 90%.
- **With 1,000 callers the delay rose above 400 ms at times, although eight gateways were there.** By then the computer itself was full: the load tool, the pretend provider, Postgres and all gateways share its 16 cores. So this chart proves that growing works, and not how fast a large cluster is.

## What breaks first

![For each part, how many times the traffic of the launch it can carry, from a free provider account at 0.002 times to the ledger at 2,200 times](charts/what-breaks-first.svg)

The launch is an [estimate](operations-v5.md#capacity-plan): 40 teams, 17 requests a second, 333 answers in progress at once.

| Order | What | When | What to do |
|---|---|---|---|
| 1 | **Quota of the providers** | Before the launch: a free account allows 8,000 tokens a minute, and 40 teams need 3.5 million | Paid accounts, and several of them on one route. [Limits for each account](decisions/0073-limits-for-provider-accounts-v1.md) keep the bill in hand |
| 2 | **Disk for traces** | At 2 times the launch, with 90 days of traces and 7 days of texts on 250 GB | Keep texts for fewer days, then object storage and ClickHouse |
| 3 | **Answers in progress at once** | At 3 times with two gateways, at 12 times with eight | Copies are added by themselves, up to eight. Beyond that, more connections to Postgres first |
| 4 | **The small models of the cache** | Not before 32 times, if every question is new | More copies. Until then the cache finds less, and nobody gets an error |
| 5 | **Postgres for traces** | At about 265 times | By then the traces are in ClickHouse |
| 6 | **The ledger** | At about 2,200 times | One ingester is fastest. Two or more wait for each other |

What else happens at ten times the traffic, such as a queue that fills in 12 minutes instead of two hours, is in [operations](operations-v5.md#what-breaks-first-at-10-times-the-traffic).

## Each part alone

![Nine small charts: for each part, how much it does a second with more and more callers](charts/each-part.svg)

A line that goes flat or down shows the most that a part can do on the cores it has. **More cores or copies help where the CPU was full.** They do not help the ledger and the audit log of one team: there each line must wait for the one before it, because it has to be exact. Both are far above what is needed.

## See for yourself

| | Run | The numbers |
|---|---|---|
| More callers, and each part | `python tests/load/run.py` ([how](../tests/load/README.md)) | [Results](../tests/load/runs/8394a05/results.md), and CPU and memory [once a second](../tests/load/runs/8394a05) |
| Gateways that come and go | `python tests/kubernetes/run.py` ([how](../tests/kubernetes/README.md)) | [Results](../tests/kubernetes/runs/91f17b4/results.md), and the [gateways](../tests/kubernetes/runs/91f17b4/gateways.csv) and [answers](../tests/kubernetes/runs/91f17b4/answers.csv) over time |
| The charts | `python scripts/draw_charts.py` | [docs/charts](charts) |

**Read them with care.** Everything ran on one computer, and the load tool with it. The providers were pretend ones that take 360 ms on purpose, so the delay is what we add. The estimates for the launch are guesses until real teams use it.
