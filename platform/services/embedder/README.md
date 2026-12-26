# embedder

Our own two small language models. The first turns a text into 384 numbers that stand for its meaning: texts that mean the same get similar numbers, also in two languages. The second, the judge, says whether two questions ask the same. They run on our own processor, so no text leaves the house and a question costs nothing.

| Address | Does |
|---|---|
| `POST /embed` | `{"kind": "question", "texts": ["…"]}`. The kind is `question` or `passage`, because the model has learned the two in different ways |
| `POST /compare` | `{"question": "…", "other": "…"}`. Answers how sure the judge is that both ask the same, from 0 to 1 |
| `GET /health` | The models are loaded |

**It cannot reach the internet.** In Docker it is alone in a network that leads nowhere, with those who ask it. The library that runs the models (onnxruntime) reports to its makers when it starts, which `src/embedder/__init__.py` and the Dockerfile switch off as well.

Only our own services reach it: the [agent runtime](../agent_runtime/README.md) for searches in documents, and the gateways for their [cache](../../../gateway/internal/cache/README.md).

| File | Job |
|---|---|
| `src/embedder/model.py` | The first model, `multilingual-e5-small`, stored in small numbers (int8) |
| `src/embedder/judge.py` | The second, `nli-deberta-v3-small`. It has learned to say whether one sentence follows from another, and is asked in both directions |
| `src/embedder/session.py` | Opens the files of both, so that they work well with few cores |
| `src/embedder/app.py` | The addresses. It works on one text at a time, and the others wait |
| `src/embedder/settings.py` | What can be chosen at the start |
| `Dockerfile` | Its own, because the files of the model are in the image. They have a checksum |
| [`tests/comparison/`](tests/comparison/README.md) | Why this first model and not another one |
| [`tests/same_question/`](tests/same_question/README.md) | Why this judge, and how often it is right |
