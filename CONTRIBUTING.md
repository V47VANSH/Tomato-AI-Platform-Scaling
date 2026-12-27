# How we work in this repository

## Commits

- One commit is one reviewable idea. It builds and its tests pass.
- Format: `type(scope): what changed`, in the imperative, under 72 characters. The body says why.
- Types: `feat`, `fix`, `test`, `docs`, `refactor`, `perf`, `chore`, `ci`.
- Scopes: `gateway`, `ingester`, `control`, `evals`, `mcp`, `embedder`, `agent`, `portal`, `contracts`, `infra`.

Example:

```
feat(gateway): open the circuit breaker after repeated failures

A provider that keeps timing out made every caller wait for the full
timeout. The breaker now skips it for 30 s after 5 failures in a row.
```

## Readable code

Someone who knows Python and Next.js, and is new to Go, must be able to read every file here. This comes before short code.

- **One file, one job.** Its name says which. When a file needs scrolling to understand, split it.
- **Whole words as names.** `remainingBudget`, not `rb`. A short name is fine only where the language expects it, such as `err` and `ctx` in Go.
- **Plain steps over clever ones.** A loop with named steps beats a compressed line, even if it is longer.
- **Small functions.** Each does what its name says and nothing else.
- **Comments say why.** In Go, also explain an idiom the first time a file uses it.
- **Every regular expression has an example** of what it matches beside it.
- **No shell scripts.** Tools are Python or Go programs. A CI step is one command that also works on a PC.
- **Each code folder has a README** that lists its files and says which to read first.

## Code

- **Small modules with one job.** A package depends on interfaces it declares, not on concrete neighbours.
- **Domain logic is pure.** Routing order, breaker state, money and redaction take values and return values. HTTP,
  Redis and Postgres live in adapters at the edge, so the rules can be tested without them.
- **Names over comments.** Comments explain why, never what.
- **No silent failure.** Every error is returned, handled or counted.
- **No secrets, raw keys or personal data in logs, tests or fixtures.** Test data is invented.

| Language | Format and lint | Types | Tests |
|---|---|---|---|
| Go | `gofmt`, `go vet`, `staticcheck` | compiler | `go test -race` |
| Python | `ruff format`, `ruff check` | `mypy --strict` | `pytest` |
| TypeScript | `prettier`, `eslint` | `tsc --strict` | `vitest`, `playwright` |

## Tools

| Tool | Version used | For |
|---|---|---|
| Docker Desktop | Compose 2.35 or later | All services and databases |
| Go | 1.27.5 | Gateway, ingester, MCP gateway, mock provider |
| Python with [uv](https://docs.astral.sh/uv/) | 3.13 | Control plane, evals, embedder, agents |
| Node | 22 | Console and support chat |

On Windows, `go test -race` needs a C compiler. It will run in CI and in a container instead.

## Settings

Copy `.env.example` to `.env` and fill it in. `.env` is never committed. Keys go only there: not in chat, notes or commits.

## Ports

| Port | Used by |
|---|---|
| 5433, 6380 | Our Postgres and Redis. The usual 5432 and 6379 are left free for other software |
| 8090, 8091 | The proxy in front of the gateways, ingester health |
| 8092, 8093 | Each gateway alone, for tests only |
| 8000, 8100, 8200, 8300, 8400 | Control plane, MCP gateway, agent runtime, embedder, eval runner |
| 8001 | Control plane, internal: for our own services and monitoring, never published |
| 8900, 8901, 3000 | Mock provider, pretend login service, console |

## Commands

| Command | Does |
|---|---|
| `docker compose up -d --wait` | **Starts everything:** the databases, their tables, and every service built so far |
| `docker compose up -d --wait --build` | The same after a change to the code |
| `docker compose --env-file .env --env-file tests/pretend-login.env up -d --wait` | Everything with a [pretend login service](platform/services/mock_login/README.md), so that the console can be tried without an account at Supabase |
| `docker compose logs -f control-plane` | Follows the log of one service |
| `python scripts/check_databases.py` | Checks that they have the designed layout |
| `python scripts/check_server.py` | Checks that [on a server](infra/server/compose.yaml) every service starts again after a crash, that logs have a limit, and that the health page can reach every part |
| `python scripts/scan_images.py` | Looks for known security holes in the images, after `docker compose build` |
| `python scripts/check_live.py <gateway> <console>` | Asks a running installation from outside, up to one answer of a real model |
| `uvx pytest==9.2.0 tests/deploy` | Tests [how a new version gets to the server](infra/server/README.md) |
| `uv run --env-file ../.env python -m control_plane.database` in `platform/` | Creates the tables and database users, or brings them up to date. The first command does this as well |
| `python scripts/check_docs.py` | Checks links, versions, the change log and the decision index. Run it before every commit |
| `python scripts/draw_charts.py` | Draws the [charts of how it grows](docs/scaling-v1.md) from the newest kept runs |
| `python scripts/new_doc_version.py` | Starts a new version of a design document |
| `go test ./internal/...` in `gateway/`, or `./tests/...` | Runs the Go unit tests, or the integration tests. More Go commands: [gateway](gateway/README.md#commands) |
| `uv run pytest -m unit` in `platform/`, or `-m integration` | Runs the Python tests of one kind. More Python commands: [platform](platform/README.md#commands) |
| [Contract tests](tests/contract/README.md#run-them) | Call the running gateways with the official OpenAI SDK |
| [Chaos tests](tests/chaos/README.md#run-them) | Stop one service after the other while callers keep asking. About 15 minutes |
| [Privacy tests](tests/privacy/README.md#run-them) | Send personal data through the platform and search everything it has kept |
| `python tests/mutation/run.py go`, or `python`, `sql`, `console`, `lua` | [Breaks the code on purpose](tests/mutation/README.md) to see whether the tests notice |
| `python tests/load/run.py` | [Measures](tests/load/README.md) how much each part can do. About 30 minutes |
| `python tests/kubernetes/run.py` | Sends a wave of callers through [a cluster on this computer](tests/kubernetes/README.md), and watches gateways come and go. About 12 minutes |
| `python tests/results/record.py` | Runs all other tests and [keeps their complete output](tests/results/README.md). At the end of each stage |
| `npm run check`, `npm test` and `npm run test:browser` in `portal/` | Checks and tests of the console. More: [portal](portal/README.md#commands) |
| `python scripts/record_provider_answers.py` | Records missing [answers of real providers](gateway/internal/providers/testdata/README.md). Uses their free quota |
| `docker compose down` | Stops everything and keeps the data |
| `docker compose down -v` | Stops them and **deletes the local data** |

`infra/postgres/init.sql` runs only when the database is first created. After changing it, delete the local data and start again.

CI runs the same checks, validates the contracts, starts everything with the one command, and searches for secrets and for known holes in the images. If all of it passes on `main`,
it [brings the commit to the live server](infra/server/README.md).

## The documents are nearly frozen

`docs/` holds the agreed design. Code may change every day; these documents should not. Treat a change to them as a change to the
agreement.

- **The file name carries the version.** Every document starts at `v1`, such as `docs/architecture-v7.md`. Only the current version is in
  `docs/`.
- **A document changes only when** the design has changed, a measurement has replaced an estimate, or something in it is wrong or
  misleading. "It could be nicer" is not a reason.
- **Any change of meaning makes the next version**, `v2`. Only spelling and broken links are fixed without one.
- **The reason is always written down**, in the [change log](docs/CHANGELOG.md): what changed, when and why.
- **Older versions are kept** in `docs/archive/`, so any past version can still be read.
- **A new document** needs a reason too. Ask first whether an existing one should carry it. Notes about work in progress never belong here.

Start a new version with the script, then edit the new file. It archives the old version, renames the file, updates every link to it and
adds the change log row:

```
python scripts/new_doc_version.py docs/database-v5.md --what "Added the invoices table" --why "Finance checks bills each month"
```

`python scripts/check_docs.py` checks names, versions, links and the change log. CI runs it on every pull request and on `main`.

## Done means

1. The behaviour has a test that fails without the change, and its values are in the [data flows](tests/data-flow.md).
2. The matching row in the [requirements](docs/product-v3.md#requirements) points to that test.
3. A new design choice has a [decision record](docs/decisions/README.md), and a changed design has a new document version. Every smaller choice has a
   row, with its reason, in [smaller choices](docs/decisions/smaller-choices.md).
4. A change to an API or event format changes [contracts](contracts/README.md) first.
5. A number we publish can be found in a kept run: [load runs](tests/load/runs/README.md) or [test results](tests/results/README.md).
