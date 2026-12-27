# Does it grow by itself?

A wave of callers in a real Kubernetes cluster, on one computer. Nobody touches the number of gateways: 50 callers come, then 1,000, then 50 again.

```
python tests/kubernetes/run.py            about 12 minutes
python tests/kubernetes/run.py --keep     leaves the cluster there, to look around
```

Needs Docker, [kind](https://kind.sigs.k8s.io) and kubectl. It makes a cluster of its own, starts [infra/kubernetes/local](../../infra/kubernetes/README.md) in it, and removes it afterwards. Your Compose platform is not touched, but stop it first: both need the same cores.

**The newest run: from 2 gateways to 8 and back, and none of 430,847 answers was lost.** [Results](runs/91f17b4/results.md) · [As a picture](../../docs/scaling-v1.md#gateways-come-and-go-by-themselves)

| File | Job |
|---|---|
| `run.py` | Makes the cluster, sends the wave, checks what must hold. Start reading here |
| `waves.js` | The callers, for [k6](https://k6.io). They run inside the cluster |
| `runs/` | Every complete run: `results.md`, the number of gateways every few seconds, and the answers in windows of ten seconds |

## What must hold

| | How it is checked |
|---|---|
| Copies are added when callers come, and leave when they have gone | The cluster is asked every few seconds |
| No answer is lost or cut off while copies come and go | Each caller reads each answer to its end. A "come back in a second" is not a loss, and is counted apart |
| A limit stays exact | At four moments a new team with 100 requests a minute sends 300 at once, through all copies. Exactly 100 may be answered |
| Every answer is billed once | The count of the callers is compared with the ledger |
| No service falls over | Restarts are counted |

## Read the numbers with care

- **The gateways are smaller here**: half a core is what each asks for, and one is the most it gets. So a wave that one computer can make is enough to need more of them. A gateway in a real cluster has twice as much ([measured alone](../load/README.md)).
- All services and the load tool share the cores of one computer. With 1,000 callers they were all in use, and the delay rose above 400 ms at times. So this shows that growing works, and not how fast a cluster is.
- The callers have five teams, because one team alone may only have 300 answers in progress at each gateway.
