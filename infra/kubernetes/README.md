# Kubernetes

The whole platform for a cluster. The live demo does not use it: it runs on [one server](../server/README.md), because one is enough there ([why both](../../docs/decisions/0074-kubernetes-for-many-gateways-v1.md)). What happens when callers come and go is [tested](../../tests/kubernetes/README.md), and drawn in [how it grows](../../docs/scaling-v1.md).

| Folder | What is in it |
|---|---|
| [base/](base/kustomization.yaml) | Our services, for any cluster |
| [local/](local/kustomization.yaml) | The same with a Postgres, a Redis and a pretend LLM provider, for a cluster on one computer |

**Read these first:** [gateway.yaml](base/gateway.yaml), the way of every request, and [autoscaling.yaml](base/autoscaling.yaml), how many copies of it there are.

## How it fits together

```
the cluster's entrance (HTTPS)  ->  proxy, 2 copies  ->  gateway, 2 to 8 copies  ->  LLM providers
                                ->  portal, the console      |
                                                             ->  Redis: limits, and the queue of what was used
                                                             ->  a disk for each copy: its journal
control-plane, ingester, embedder, agent-runtime, eval-runner, mcp-gateway: inside only
```

## Why it is built like this

| Choice | Reason |
|---|---|
| **A copy is added at 60% CPU** | The CPU is what runs out first, and near 90% everybody waits ([measured](../../tests/load/README.md#the-gateway)) |
| **Copies come quickly and leave slowly** | Callers wait for a new copy, and nobody waits for an old one to go. A copy that leaves has up to 285 seconds to finish its answers |
| **Gateways are a StatefulSet** | Each writes what was used into a journal before it tells the caller. The disk stays when a copy leaves, so nothing that was billed can be lost |
| **The proxy asks each second which gateways are ready** | A usual service shares out connections, not requests. Callers who are connected already would never reach a new copy |
| **Limits need nothing new** | They are counted in Redis, which all copies share. While Redis is away, each copy allows an eighth, because there can be eight |
| **The database is prepared by a job** | It creates and changes the tables. All services wait until it is done |
| **No rights, no root, a disk that cannot be written to** | As in Compose: [safer-pods.yaml](base/safer-pods.yaml) and [safer-containers.yaml](base/safer-containers.yaml) are laid over every service |
| **Only the proxy and the console can be reached from outside** | [network.yaml](base/network.yaml). The embedder, which reads texts of all teams, cannot send anything anywhere |

## Try it on your computer

Needs Docker, [kind](https://kind.sigs.k8s.io) and kubectl, about 6 GB of free memory, and no settings:

```
python tests/kubernetes/run.py --keep
kubectl --context kind-tomato-test -n tomato get pods,hpa
kubectl --context kind-tomato-test -n tomato port-forward service/proxy 8099:8090
curl -X POST http://localhost:8099/api/eval/team -H "Content-Type: application/json" -d "{}"
kind delete cluster --name tomato-test
```

## Use it in a real cluster

1. Bring a managed Postgres 17 with pgvector and a Redis that keeps its data. In the cluster their names must be `postgres` and `redis`, for example as services of the type `ExternalName`.
2. The cluster needs its metrics server, and a network plugin that follows network policies.
3. Put our images into a registry, and name it in a folder of your own beside `local/`, under `images`.
4. Make the secret from a filled-in `.env`: `kubectl -n tomato create secret generic tomato --from-env-file=.env`. For more than a trial, let a secret manager write it.
5. `kubectl apply -k` your folder, and point the entrance of the cluster at the services `proxy` and `portal`.

**Before you allow more than 8 gateways:** each opens up to 10 connections to Postgres, and a copy of the control plane up to 75. Add them up, raise `max_connections` or put PgBouncer in between, and set `GATEWAY_COPIES` to the same number as `maxReplicas`.
