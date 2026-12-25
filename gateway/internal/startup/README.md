# startup

| File | Job |
|---|---|
| `settings.go` | What can be chosen when the gateway starts |
| `gateway.go` | Serves, for models or for tools, and stops without losing an answer |
| `parts.go` | Connects the parts that both kinds of gateway have |
| `others.go` | Connects us with Redis: new settings, copies of them, and what other gateways found out |

`compose.yaml` runs two gateways behind a proxy, whose settings are in `infra/proxy/Caddyfile` ([decision](../../../docs/decisions/0034-two-gateways-behind-a-proxy-v1.md)).

**How it stops:** `/ready` says no, a pause lets the load balancer notice, the door closes, and open answers finish. No request lasts longer than 90 seconds, so 95 are enough.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `TOMATO_GATEWAY_TOKEN` | none, must be set | Proves to the control plane that we are the gateway |
| `TOMATO_ENCRYPTION_KEY` | none, must be set | Opens and seals the copies of the settings. The control plane needs the same one |
| `REDIS_LIMITS_URL` | `redis://127.0.0.1:6380/0` | Redis. Without it the gateway goes on for 15 minutes, [within small limits](../limits/README.md#when-redis-is-away) |
| `REDIS_QUEUE_URL` | `redis://127.0.0.1:6380/1` | Where traces wait. The same Redis while we are small, and one of its own later |
| `GATEWAY_TRACES_WAITING` | 5000 | How many may wait there. Each has 35 KB at most |
| `TOMATO_STATE_DIR` | `.state` | Our own folder on disk, for the journal and a copy of the settings. Two gateways never share one |
| `TOMATO_JOURNAL_TOKEN` | none, must be set | Proves to the ingester that we are a gateway |
| `GATEWAY_INGESTER` | `http://127.0.0.1:8091` | The ingester, which compares our journal with the ledger |
| `GATEWAY_COPIES` | 2 | How many gateways run. While Redis is away, each allows its share of the requests per minute |
| `GATEWAY_ADDRESS` | `127.0.0.1:8090` | Where callers reach us |
| `TOOL_GATEWAY_ADDRESS` | `127.0.0.1:8100` | The same for the gateway for tools, which reads all other variables too |
| `GATEWAY_AGENT_RUNTIME` | `http://127.0.0.1:8200` | The agent runtime. Only the gateway for tools asks it, for searches in documents |
| `GATEWAY_CONTROL_PLANE` | `http://127.0.0.1:8001` | The control plane's internal address |
| `GATEWAY_REQUESTS` | 500 | Answers in progress at once. [Measured](../../../tests/load/README.md) for 2 cores |
| `GATEWAY_REQUESTS_PER_TEAM`, `GATEWAY_REQUESTS_PER_MODEL` | 300, 400 | Of these, for one team, or by one model |
| `GATEWAY_BODY_MEGABYTES` | 256 | Memory for all request bodies together |
| `TOMATO_EVAL_HOOKS`, `TOMATO_EVAL_ROUTE` | `0`, `default` | The evaluators' test hooks, and the shared route of their teams. The control plane needs the same two |
| `TOMATO_EVAL_ALLOWANCE_INR` | 1000 | What all of these teams may spend together in a day, in rupees |
| `GATEWAY_BEHIND_PROXY` | `0` | `1`: every call comes through our own proxy, so its header with the caller's address can be trusted |
| `GATEWAY_LONGEST_CACHE_SEARCH` | `100ms` | How long a request waits for the cache at most. On a slow processor our two small models need more, and then only questions in the same words are found |
| `GATEWAY_PAUSE_BEFORE_STOPPING` | `5s` | See above |

The keys of the providers are read from the variables that the settings snapshot names, such as `GROQ_API_KEY`.
