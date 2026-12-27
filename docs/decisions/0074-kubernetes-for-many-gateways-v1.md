# 0074. Kubernetes for many gateways, one server for the demo

- **Version:** 1
- **Status:** Accepted

## Context

The live platform runs on one server with Compose. That is enough for the launch: one gateway answers 1,365 requests a second with 11 ms of delay, and we expect 17. But one server is also one thing that can fail, and somebody has to add gateways by hand when more callers come. A company with 40 teams will ask how it goes on.

## Decision

**The files for Kubernetes are in the repository, and tested**: [`infra/kubernetes`](../../infra/kubernetes/README.md) holds all services, and [a test](../../tests/kubernetes/README.md) sends a wave of callers through a real cluster. The live demo stays on one server.

**The number of gateways follows their CPU**, from 2 to 8 copies, at 60%. In the [load tests](../../tests/load/README.md#the-gateway) the CPU ran out before memory, connections or Redis. Open answers show in it too: 500 answers of 20 seconds use a third of 2 cores.

**Each gateway keeps a disk of its own.** It writes what was used to a journal before the caller has the answer. The disk stays when the copy leaves, and the next copy with its number hands over what is missing in the ledger. So a copy may go at any moment.

**The proxy looks for the gateways itself**, each second, and gives a new request to the one with the fewest open answers.

**All tests of the pipeline still use Compose.** The pipeline only checks that the files for Kubernetes can be put together and are valid. The wave needs too many cores for the free computers of GitHub, so it is run by hand and its results are kept.

## Alternatives considered

- **The demo in Kubernetes as well.** Shows more, and costs more: a managed cluster, a managed Postgres and Redis, and more that can go wrong while others try it. With one machine underneath it would also survive nothing more.
- **Count open answers instead of CPU.** Closer to what a gateway limits. It needs Prometheus and an adapter in every cluster, and the CPU gives the same answer so far. Better once answers become much longer.
- **A Helm chart.** Usual for software that strangers install with many choices. We have one platform with a few places to change, and Kustomize is part of kubectl.
- **A Deployment for the gateways, and the journal in Redis or Postgres.** Simpler files. But then a gateway could no longer answer when that one is away, which is what the journal is for ([0022](0022-usage-journal-v1.md)).

## Consequences

- The same platform is described twice, in Compose and here. A new setting must go into both.
- Redis and Postgres do not grow by themselves. How far they reach is in [how it grows](../scaling-v1.md).
- More than 8 gateways need more connections to Postgres first, and `GATEWAY_COPIES` with the same number.
- The files were tested on one computer, not with several machines or a cloud.
