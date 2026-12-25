# Contract tests

The official OpenAI Python SDK, unchanged, against any service that speaks its format. If these pass, a product team only has to change the address.

| File | Job |
|---|---|
| `test_chat_completions.py` | OpenAI's format: plain and streamed answers, plain and streamed tool calls, and the answer after a tool's result |
| `test_responses.py` | OpenAI's newer format, with the SDK's strict check of types |
| `test_tasks.py` | Embeddings and moderation, if a model for them is named |
| `test_gateway.py` | What the brief asks beyond that: unknown models, failing providers, clear errors |
| `test_limits_and_guardrails.py` | Requests per minute, budgets, blocked topics, personal data and JSON schemas, each with a team of its own |
| `conftest.py` | The address, key and model names. pytest reads it by itself |
| `requirements.txt` | Exact versions of the SDK and pytest |

## Run them

Against our two gateways with the mock provider. In the main folder:

```
docker compose --env-file .env --env-file tests/test-hooks.env up -d --wait
uv run --no-project --python 3.13 --with-requirements tests/contract/requirements.txt pytest tests/contract --tool-model mock-a-tool-call --mock http://127.0.0.1:8900 --embedding-model mock-a-embedding --moderation-model mock-a-moderation
```

The tests make their own team and key through the evaluators' hook. Where that is switched off, put a key into `CONTRACT_API_KEY`.

Against a deployment with real models, `auto` serves for everything:

```
... pytest tests/contract --address https://gateway.example.com
```

Against the mock provider alone, to know whether a failure is ours or its:

```
CONTRACT_API_KEY=none ... pytest tests/contract/test_chat_completions.py --address http://127.0.0.1:8900 --model mock-ok --tool-model mock-tool-call
```
