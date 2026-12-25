# agent_runtime

Runs the agents that people make in the console ([decision](../../../docs/decisions/0059-agents-are-applications-v1.md)). It also reads the documents of the knowledge bases, and searches in them ([decision](../../../docs/decisions/0057-knowledge-for-the-company-v1.md)).

**A question to an agent on its way:** the console, a program or the timetable writes a run into the database. A worker here takes it and gets a pass from the control plane. Then it asks the model, does what the model wants, and shows it the results, until there is an answer. Models and tools are asked through the same gateways as by everybody else, so all rules are there and none is here. If a person must allow a call, the run is put aside, and goes on after the decision.

**A document on its way:** the console stores the file. A worker here takes it, reads its text, looks for secrets and personal data, cuts it into passages, asks the [embedder](../embedder/README.md) for their meaning, and tries the saved questions. Then a second person approves it in the console, and it is found.

**A search on its way:** a program asks the gateway for tools, which knows who may search where, and asks us.

| File, in reading order | Job |
|---|---|
| `src/agent_runtime/agents/engine.py` | One run of an agent: ask, do, ask again. **Start here for agents** |
| `src/agent_runtime/agents/toolbox.py` | What this agent can use, as functions for the model |
| `src/agent_runtime/agents/gateway.py` | Asks models and tools, with a pass for this agent and this person |
| `src/agent_runtime/agents/worker.py` | Takes one run after the other, stops what somebody has stopped, and begins what is in the timetables |
| `src/agent_runtime/agents/api.py` | The address for programs |
| `src/agent_runtime/agents/networks.py` | From where a program calls, and whether its key works from there |
| `src/agent_runtime/agents/storage.py` | All SQL about runs |
| `src/agent_runtime/agents/parts.py` | Puts these together |
| `src/agent_runtime/knowledge/indexer.py` | Makes uploaded files ready. **Start here for documents** |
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
| `POST /v1/agents/{name}/runs`, `GET /v1/agents/runs/{id}` | For programs, with a key for agents |
| `GET /health` | It runs |

Its database user `agent_runtime` can read files and write passages. It cannot approve a version or change who may search.

The tests with a real database are [beside those of the control plane](../control_plane/tests/integration/database), in `test_agents.py` and `test_knowledge.py`, because an agent and a document both go through the two services.
