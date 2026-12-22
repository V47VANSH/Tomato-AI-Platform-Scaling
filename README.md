# Tomato AI Platform

One OpenAI-compatible gateway that all of Tomato's product teams use to reach LLM providers, and a
management console to control and watch it.

Tomato has 40 product teams calling five LLM providers directly. The bill is unpredictable, one provider
outage took customer support down for three hours, nobody knows which prompt version is live, and customer
phone numbers leak into logs. This platform puts one controlled door in front of every provider.

> **Status: the foundation is built.** The database with its safety rules, the frame of the control plane and a mock LLM
> provider run with one command. The gateway itself is next. This section will carry the live links and load-test
> numbers once they exist.

## What is in it

| Part | What it does |
|---|---|
| **Gateway** | OpenAI-compatible API with routing, fallback, budgets, caching and guardrails |
| **Console** | Internal web portal for teams, keys, budgets, models, routes, prompts, evals, traces and MCP servers |
| **Trace pipeline** | Records every request without slowing it down |
| **Eval runner** | Compares prompt versions and models on accuracy, latency and cost |
| **MCP gateway** | Registers MCP tool servers and controls which team may use which tool |
| **Support chat** | Where customers talk to the refund agent. Separate from the console, which is for employees |
| **Agent runtime** | Runs agents that teams set up in the console, with their own documents and tools. A refund agent is the first |

## Where to read

| Document | Answers |
|---|---|
| [Product](docs/product-v1.md) | Who uses each part, how the demo runs, and what must be true at the end |
| [Architecture](docs/architecture-v1.md) | The services, the files, one request step by step, and a glossary |
| [Database](docs/database-v1.md) | Every table and why it exists |
| [Operations](docs/operations-v1.md) | Targets, capacity, metrics, and what happens in each outage |
| [Decisions](docs/decisions/README.md) | Every design choice, its alternatives and its cost |
| [Testing](tests/README.md) | How correctness, resilience and speed are proven |
| [Contracts](contracts/README.md) | The exact API and event formats |
| [Contributing](CONTRIBUTING.md) | Tools, commands and code rules |

The documents in [docs](docs/README.md) are versioned and nearly frozen: each change needs a written reason
([rules](CONTRIBUTING.md#the-documents-are-nearly-frozen), [change log](docs/CHANGELOG.md)).

## Repository layout

```
gateway/     Go: the gateway, the MCP gateway, the trace ingester and the mock provider
platform/    Python: control plane, eval runner, embedder, agent runtime
portal/      TypeScript: the Next.js console
contracts/   API and event formats shared by all services
infra/       Container and deployment files
scripts/     Small checks and helpers in Python
tests/       Tests that cross service boundaries: contract, chaos, load
docs/        Versioned design documents, decisions, archive and change log
```

## Run it

Needs Docker Desktop.

```
cp .env.example .env
docker compose up -d --wait
```

This starts everything built so far, creates the tables, and waits until all of it is healthy.

| Address | What |
|---|---|
| `http://localhost:8000/health` | Control plane |
| `http://localhost:8900/v1` | [Mock provider](gateway/internal/mockprovider/README.md), a pretend LLM provider in OpenAI's format |
| `localhost:5433`, `localhost:6380` | Postgres with pgvector, holding the main and telemetry databases, and Redis |

`python scripts/check_databases.py` confirms the layout of the databases. All other commands: [contributing](CONTRIBUTING.md#commands).
