# platform (Python)

One `uv` workspace. Each service is its own package; shared database models live in one library package.

| Package | Job |
|---|---|
| `control_plane` | Settings, console API, migrations. Creates the team when the gateway passes on a [test hook](../docs/decisions/0028-test-hooks-v1.md) |
| `eval_runner` | Runs prompt and model comparisons through the gateway |
| `embedder` | Text to vector, on the CPU |
| `agent_runtime` | Runs saved agents, indexes and searches knowledge. Holds the refund agent and its mock orders |

**Rule:** no package here calls an LLM provider directly. Everything goes through the gateway with a team key.

Layers inside each package: [architecture](../docs/architecture-v1.md#python-and-console-structure). Not implemented yet.

## Starting point for the first code

- Python 3.13. One `pyproject.toml` here lists the packages of the workspace; each package has its own beside its code.
- Libraries: FastAPI, Pydantic, SQLAlchemy 2, Alembic, `asyncpg`, `httpx`, `prometheus-client`. Tests use `pytest`.
- Shared code, such as logging that removes secrets, goes in `packages/common`. Database models go in `packages/database`.
- Services are in `services/<name>`, for example `services/control_plane`, with the four layers linked above.
