# common

What every Python service needs around its own work.

## Files, in reading order

| File | Job |
|---|---|
| `web.py` | The frame of a service: gives each request an id, logs and counts it, answers `/health` |
| `logs.py` | Writes JSON lines and passes every line through the redaction |
| `conversations.py` | Encrypts what was said to an agent, so that only its conversation can open it |
| `ask_gateway.py` | Asks a gateway of ours, and waits if it is busy |
| `redaction.py` | Finds and hides secrets and personal data. Pure functions |
| `tracing.py` | The id that joins the log lines of one request, also across services |
| `metrics.py` | The numbers for Prometheus |

## What never appears in a log

Hidden by field name (`password`, `api_key`), by value (the secrets the service was started with) and by shape (keys, tokens, phone numbers, email
addresses, Aadhaar and PAN). `tests/integration/test_requests_and_logs.py` plants them everywhere and searches all output.

The redaction here is for our own logs. Personal data in customers' prompts is a different task and belongs to the gateway.
