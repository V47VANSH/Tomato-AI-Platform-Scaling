# Chaos tests

Twenty callers keep asking while we stop one service after the other. Everything runs for real, except the LLM providers.

| File | Job |
|---|---|
| `test_services_stop.py` | **Start here.** What must happen when each service stops |
| `test_records_survive.py` | Every answer is in the ledger exactly once, whatever stops or forgets |
| `callers.py` | The callers. They count answers and failures |
| `services.py` | Stops and starts the services of `compose.yaml`, and no others |
| `requirements.txt` | Exact versions of the OpenAI SDK and pytest |

| What happens | What must be true |
|---|---|
| A gateway stops in the usual way, then the other one | No answer is lost |
| A gateway dies | At most its open answers break. A second later nobody notices |
| The control plane, Postgres, Redis or the ingester stops for 12 seconds | Nobody notices, and afterwards the ledger has every answer once |
| The ingester dies three times | Nothing is counted twice |
| Redis forgets everything | Nobody notices. The budgets are filled again from the ledger, and lost records come from the gateways' journals |
| Both gateways start while the control plane is away, then with Redis away too | They start from a copy. A key they do not know gets a 503, not a 401 |
| All providers are away | A 503 within 30 seconds, with the time to try again. It works again by itself |
| A key is revoked | Both gateways refuse it within a second |

Failures of a single provider need no stopped service: `tests/contract/test_gateway.py` and `gateway/tests/gateway` cover them.

## Run them

They stop services, so do not run them while you use the local platform. They take about 15 minutes, half of it waiting for the journal, and need test hooks and the mock provider. In the main folder:

```
docker compose --env-file .env --env-file tests/test-hooks.env up -d --wait --build
uv run --no-project --python 3.13 --with-requirements tests/chaos/requirements.txt pytest tests/chaos
```

Afterwards, `docker compose up -d --wait` goes back to your own settings.
