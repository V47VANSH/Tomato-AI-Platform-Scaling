# agent_runtime

Reads the documents of the knowledge bases and searches in them ([decision](../../../docs/decisions/0057-knowledge-for-the-company-v1.md)). Later it also runs agents.

**A document on its way:** the console stores the file. A worker here takes it, reads its text, looks for secrets and personal data, cuts it into passages, asks the [embedder](../embedder/README.md) for their meaning, and tries the saved questions. Then a second person approves it in the console, and it is found.

**A search on its way:** a program asks the gateway for tools, which knows who may search where, and asks us.

| File, in reading order | Job |
|---|---|
| `src/agent_runtime/knowledge/indexer.py` | Makes uploaded files ready. **Start here** |
| `src/agent_runtime/knowledge/reader.py` | Gets the text out of Markdown, text, PDF and Word. It runs as a process of its own |
| `src/agent_runtime/knowledge/reading.py` | Starts that process, and stops it when it takes too long |
| `src/agent_runtime/knowledge/passages.py` | Cuts a text into parts that a search can find |
| `src/agent_runtime/knowledge/findings.py` | Personal data, secrets, and sentences that give orders to a model |
| `src/agent_runtime/knowledge/search.py` | Answers a question, and writes what the model reads |
| `src/agent_runtime/knowledge/storage.py` | All SQL about documents |
| `src/agent_runtime/knowledge/housekeeping.py` | Forgets old searches |
| `src/agent_runtime/embedder.py` | Asks the embedder |
| `src/agent_runtime/app.py`, `settings.py`, `database.py`, `__main__.py` | The address, the settings, the connections, and the start on port 8200 |

| Address | Does |
|---|---|
| `POST /internal/knowledge/search` | Only the gateway for tools may ask |
| `GET /health` | It runs |

Its database user `agent_runtime` can read files and write passages. It cannot approve a version or change who may search.

The tests with a real database are [beside those of the control plane](../control_plane/tests/integration/database/test_knowledge.py), because a document goes through both services.
