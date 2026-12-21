# 0002. Go for traffic, Python for AI work and administration, TypeScript for screens

- **Version:** 1
- **Status:** Accepted

## Context

Python and TypeScript are the languages we know best; Go is new to us. Go is therefore used only where it is the better fit, and the code must
stay easy to read.

## Decision

The question for each service: **does live traffic pass through it, or does it need an AI or administration library?**

| Service | Language | Why |
|---|---|---|
| Gateway | Go | Holds every open stream. [Measured](#measurement): at 300 streams on one core Go added 4 ms at p95 and Python 86 ms |
| Ingester | Go | Shares the record formats and Redis code with the gateway |
| Mock provider | Go | Must be faster than the gateway it tests |
| **MCP gateway** | **Go** (was Python) | It is also a gateway: it checks a key, checks permission, hides personal data, forwards and records. In Go it uses the same code for this. Security rules are then written once. The [official Go library](https://github.com/modelcontextprotocol/go-sdk) supports the July 2026 MCP version |
| Control plane | Python | Forms, permissions and database changes, with little traffic. FastAPI, SQLAlchemy and Alembic fit this well, and it is the largest service, so it helps that we know the language well |
| Eval runner | Python | Its time is spent waiting for models. Scoring libraries are in Python |
| Embedder | Python | The model libraries are in Python; the heavy work inside them is compiled code |
| Agent runtime | Python | Its time is spent waiting for models and tools. Document reading and agent libraries are strongest in Python |
| Console, support chat | TypeScript | Next.js |

## Alternatives considered

- **Python everywhere.** One language fewer. It meets the 50 ms target at 50 streams, but needs about 1.3 to 1.6 times the CPU and one process per core. Each process would hold its own settings and breaker state.
- **Celery for background work.** Good for many small independent jobs. Celery does not serve live streams, so it cannot replace the gateway. For evals and document indexing, a job is a row in Postgres that the console shows and a worker claims; Celery would add a second place to look.
- **Go everywhere.** The control plane would gain little speed that anyone notices, and evals, embeddings and document reading would lose their libraries.
- **Rust or C++.** Faster still, but much harder to read, and nobody here knows them.
- **MCP gateway in Python**, the first plan. FastMCP is pleasant, but key checks, permissions and redaction would exist twice.

## Consequences

- We must learn Go. The [readability rules](../../CONTRIBUTING.md#readable-code) keep it approachable.
- The agent runtime still checks keys and passes in Python. Shared test cases in `contracts/` must pass in both languages.
- Three toolchains to install, lint and test.

## Measurement

### Method

The same small gateway was written twice, about 70 lines of Go and 60 of Python. Each checks a key, reads the request, calls a provider and
streams the answer, reading every piece as our real gateway must. Python used its fastest common libraries: uvicorn with uvloop, aiohttp
and orjson.

- A fake provider answered after exactly 200 ms, then sent 60 pieces, 20 ms apart. Anything slower is time the gateway added.
- Each gateway ran in a Linux container limited to **one CPU core**. Each run lasted about 13 seconds.
- Machine: Windows 11 laptop, 16 logical cores, Docker Desktop. The test program itself added about 1 to 1.5 ms.

### Result

Time added before the first word, in milliseconds:

| Open streams | Go p50 | Go p95 | Python p50 | Python p95 | CPU used, Go | CPU used, Python |
|---|---|---|---|---|---|---|
| 50 | 1.2 | 1.8 | 1.8 | 2.7 | 2.7 s | 3.6 s |
| 150 | 1.3 | 2.2 | 2.9 | 8.0 | 5.6 s | 9.1 s |
| 300 | 1.6 | 3.8 | 58.6 | 86.0 | 9.5 s | 12.7 s |
| 1,000 | 346 | 919 | not run | not run | 12.7 s | |

An earlier run gave the same picture at 50 streams. At 300, Go was at 6.1 ms p95 and Python at 1,065 ms.

### What it means

- At the brief's 50 streams **both pass** the 50 ms target easily.
- Our estimated launch peak is 333 streams. One core of Go handles 300 with little delay. One core of Python is already full.
- Python needed about 1.3 to 1.6 times the CPU. It would work with more processes. Go is better here, not the only possibility.
- One core of Go was full somewhere between 300 and 1,000 streams. Go also needs more cores and copies at 10 times the load.

### Limits of this test

One laptop, short runs, and a gateway with no budgets, cache or tracing. The real gateway will do more work per request, so these numbers
compare the two languages and are **not** a claim about our product. Load tests of the real gateway measure that.