# platform (Python)

One `uv` workspace. Each service is its own package; shared database models live in one library package.

| Package | Job |
|---|---|
| `control_plane` | Settings, console API, migrations. Creates the team when the gateway passes on a [test hook](../docs/decisions/0028-test-hooks-v1.md) |
| `eval_runner` | Runs prompt and model comparisons through the gateway |
| `embedder` | Text to vector, on the CPU |
| `mock_login` | A pretend Supabase for tests. Never part of a deployment |
| `agent_runtime` | Runs saved agents, indexes and searches knowledge. Holds the refund agent and its mock orders |

**Rule:** no package here calls an LLM provider directly. Everything goes through the gateway with a team key.

Layers inside each package: [architecture](../docs/architecture-v6.md#python-and-console-structure).

**Built so far:** [common](packages/common/README.md), the [control plane](services/control_plane/README.md), the [embedder](services/embedder/README.md), the [agent runtime](services/agent_runtime/README.md), the [eval runner](services/eval_runner/README.md), and the pretend [login service](services/mock_login/README.md). Read them in that order.

## Rules for the code here

- Python 3.13. `pyproject.toml` here lists the packages of the workspace and the tools; each package has its own beside its code. Versions are exact, and
  `uv.lock` fixes everything below them.
- Libraries: FastAPI, Pydantic, SQLAlchemy 2, Alembic, `asyncpg`, `prometheus-client`. Migrations use `psycopg`, which can run a file of several
  statements. Tests use `pytest`.
- Shared code, such as logging that removes secrets, goes in `packages/common`. Database models go in `packages/database`.
- Services are in `services/<name>`, for example `services/control_plane`, with the layers linked above.

## Commands

Run them in this folder.

| Command | Does |
|---|---|
| `uv sync --all-packages` | Installs everything into `.venv` |
| `uv run pytest -m unit` | One rule alone, in about 5 seconds. These tests cannot open a connection |
| `uv run pytest -m integration` | Several parts together. The [database tests](services/control_plane/tests/integration/database/README.md) need Docker |
| `uv run pytest --cov` | Both, and which branches of the code no test reached |
| `uv run mypy` | Checks the types |
| `uv run ruff check ..` and `uv run ruff format ..` | Finds mistakes, and formats all Python in the repository |
| `uv run --env-file ../.env python -m control_plane.database` | Creates the database users and brings the [tables](services/control_plane/src/control_plane/database/README.md) up to date |
| `uv run --env-file ../.env python -m control_plane` | Starts the control plane on ports 8000 and 8001 |
