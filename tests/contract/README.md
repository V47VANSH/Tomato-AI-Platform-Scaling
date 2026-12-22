# Contract tests

The official OpenAI Python SDK, unchanged, against any service that speaks its format. If these pass, a product team only has to change the address.

| File | Job |
|---|---|
| `test_chat_completions.py` | Plain and streamed answers, plain and streamed tool calls, and the answer after a tool's result |
| `conftest.py` | The address, key and model names. pytest reads it by itself |
| `requirements.txt` | Exact versions of the SDK and pytest |

## Run them

Against the mock provider. Start it first with `go run ./cmd/mockprovider` in `gateway/`, then in the main folder:

```
uv run --no-project --with-requirements tests/contract/requirements.txt pytest tests/contract
```

Against something else, add its address and models. The key is read from `CONTRACT_API_KEY`:

```
... pytest tests/contract --address http://localhost:8090 --model auto --tool-model auto
```
