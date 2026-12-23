# startup

| File | Job |
|---|---|
| `settings.go` | What can be chosen when the gateway starts |
| `gateway.go` | Connects the parts, serves, and stops without losing an answer |

**How it stops:** `/ready` says no, a pause lets the load balancer notice, the door closes, and open answers finish. No request lasts longer than 90 seconds, so 95 are enough.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `TOMATO_GATEWAY_TOKEN` | none, must be set | Proves to the control plane that we are the gateway |
| `GATEWAY_ADDRESS` | `127.0.0.1:8090` | Where callers reach us |
| `GATEWAY_CONTROL_PLANE` | `http://127.0.0.1:8001` | The control plane's internal address |
| `GATEWAY_REQUESTS` | 1000 | Answers in progress at once |
| `GATEWAY_REQUESTS_PER_TEAM`, `GATEWAY_REQUESTS_PER_MODEL` | 400 each | Of these, for one team, or by one model |
| `GATEWAY_BODY_MEGABYTES` | 256 | Memory for all request bodies together |
| `TOMATO_EVAL_HOOKS`, `TOMATO_EVAL_ROUTE` | `0`, `default` | The evaluators' test hooks, and the shared route of their teams. The control plane needs the same two |
| `GATEWAY_BEHIND_PROXY` | `0` | `1`: every call comes through our own proxy, so its header with the caller's address can be trusted |
| `GATEWAY_PAUSE_BEFORE_STOPPING` | `5s` | See above |

The keys of the providers are read from the variables that the settings snapshot names, such as `GROQ_API_KEY`.
