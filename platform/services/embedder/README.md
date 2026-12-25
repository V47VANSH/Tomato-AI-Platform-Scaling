# embedder

Turns a text into 384 numbers that stand for its meaning. Texts that mean the same get similar numbers, also in two languages. It runs on our own processor, so no text leaves the house and a question costs nothing.

| Address | Does |
|---|---|
| `POST /embed` | `{"kind": "question", "texts": ["…"]}`. The kind is `question` or `passage`, because the model has learned the two in different ways |
| `GET /health` | The model is loaded |

Only our own services reach it: the [agent runtime](../agent_runtime/README.md) for searches in documents.

| File | Job |
|---|---|
| `src/embedder/model.py` | The model itself, `multilingual-e5-small`, stored in small numbers (int8) |
| `src/embedder/app.py` | The address. It works on a few texts at the same moment, and the others wait |
| `src/embedder/settings.py` | What can be chosen at the start |
| `Dockerfile` | Its own, because the files of the model are in the image. They have a checksum |
| [`tests/comparison/`](tests/comparison/README.md) | Why this model and not another one |
