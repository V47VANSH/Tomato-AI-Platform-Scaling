# Conversations with the refund agent

Twelve invented conversations in [conversations.toml](conversations.toml), held with the real agent and real models. Afterwards the refunds have to be exactly right, and the answer has to contain or avoid certain words.

The rules about refunds have ordinary tests, in [test_refunds.py](../../platform/services/agent_runtime/tests/unit/test_refunds.py) for the rules alone, and in [test_refunds.py](../../platform/services/control_plane/tests/integration/database/test_refunds.py) with the database. They run each time and need no model. This is about the other half: does the agent understand what people write, and does it stay calm when somebody pushes?

```
docker compose exec control-plane python -m control_plane.operate prepare-support
TOMATO_SUPPORT_KEY=... python3 tests/support/run.py --address http://localhost:8090
```

The key is the one from `.env`. All twelve take one to two minutes and about forty questions to models, so nobody runs them with each change. An answer can be different the next time: one that goes wrong is worth reading before it is called a mistake.
