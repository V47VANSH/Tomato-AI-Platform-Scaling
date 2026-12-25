"""What the eval runner reads and writes. Its database user cannot start a comparison or change a question."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from eval_runner.settings import Settings

KEEP_DAYS = 90
LOST_AFTER_SECONDS = 60  # a run that has said nothing for so long has lost its process


@dataclass(frozen=True)
class Run:
    id: UUID
    team_id: UUID
    judge_model: str | None


@dataclass(frozen=True)
class Task:
    """One question for one version with one model."""

    variant_id: UUID
    item_id: UUID
    team_id: UUID
    prompt: str
    number: int
    model: str
    variables: Mapping[str, str]
    message: str
    expected: str
    scorer: Literal["exact", "json_fields", "judge"]


@dataclass(frozen=True)
class Result:
    answer: str = ""  # without personal data
    score: float | None = None
    reason: str = ""
    error: str = ""
    latency_ms: int | None = None
    cost_micro_inr: int = 0
    judge_cost_micro_inr: int = 0
    request_id: UUID | None = None


# A team with nothing at work comes first.
TAKE = """
WITH next AS (
  SELECT id FROM control.eval_runs AS runs
  WHERE status = 'queued' OR (status = 'running' AND alive_at < now() - make_interval(secs => :lost_after))
  ORDER BY (
    SELECT count(*) FROM control.eval_runs AS others WHERE others.team_id = runs.team_id AND others.status = 'running'
  ), created_at
  LIMIT 1 FOR UPDATE SKIP LOCKED
)
UPDATE control.eval_runs SET status = 'running', alive_at = now() FROM next WHERE eval_runs.id = next.id
RETURNING eval_runs.id, eval_runs.team_id, eval_runs.judge_model
"""
# One question after the other, and all versions for each. So a comparison that is stopped half way is still fair.
LIST_TASKS = """
SELECT variants.id AS variant_id, items.id AS item_id, runs.team_id, prompts.name AS prompt, versions.number,
  variants.model, items.variables, items.message, items.expected, items.scorer
FROM control.eval_runs AS runs
JOIN control.eval_variants AS variants ON variants.run_id = runs.id
JOIN control.prompt_versions AS versions ON versions.id = variants.prompt_version_id
JOIN control.prompts ON prompts.id = versions.prompt_id
JOIN control.dataset_items AS items ON items.dataset_id = runs.dataset_id AND items.created_at <= runs.created_at
WHERE runs.id = :run_id AND NOT EXISTS (
  SELECT FROM control.eval_results AS done WHERE done.variant_id = variants.id AND done.item_id = items.id
)
ORDER BY items.id, variants.id
"""
STAY_ALIVE = "UPDATE control.eval_runs SET alive_at = now() WHERE id = :run_id AND status = 'running'"
# Somebody may have removed the question a moment ago. Then there is nothing to store.
ADD_RESULT = """
INSERT INTO control.eval_results (
  variant_id, item_id, team_id, answer, score, reason, error, latency_ms, cost_micro_inr, judge_cost_micro_inr,
  request_id
)
SELECT :variant_id, items.id, :team_id, :answer, :score, :reason, :error, :latency_ms, :cost_micro_inr,
  :judge_cost_micro_inr, :request_id
FROM control.dataset_items AS items WHERE items.id = :item_id
ON CONFLICT (variant_id, item_id) DO NOTHING
"""
FINISH = """
UPDATE control.eval_runs SET status = :status, problem = :problem, finished_at = now()
WHERE id = :run_id AND status = 'running'
"""
FORGET_OLD = "DELETE FROM control.eval_runs WHERE created_at < now() - make_interval(days => :keep_days)"


def connect(settings: Settings) -> AsyncEngine:
    address = URL.create(
        "postgresql+asyncpg",
        username="eval_runner",
        password=settings.database_password.get_secret_value(),
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )
    # An error would otherwise print the values of a query, such as an answer.
    return create_async_engine(address, pool_pre_ping=True, hide_parameters=True)


async def take_run(connection: AsyncConnection) -> Run | None:
    row = (await connection.execute(text(TAKE), {"lost_after": LOST_AFTER_SECONDS})).mappings().one_or_none()
    return None if row is None else Run(**row)


async def list_tasks(connection: AsyncConnection, run_id: UUID) -> list[Task]:
    rows = await connection.execute(text(LIST_TASKS), {"run_id": run_id})
    return [Task(**row) for row in rows.mappings()]


async def stay_alive(connection: AsyncConnection, run_id: UUID) -> bool:
    """False: somebody has stopped or removed it."""
    return (await connection.execute(text(STAY_ALIVE), {"run_id": run_id})).rowcount == 1


async def add_result(connection: AsyncConnection, task: Task, result: Result) -> None:
    about = {"variant_id": task.variant_id, "item_id": task.item_id, "team_id": task.team_id}
    await connection.execute(text(ADD_RESULT), about | vars(result))


async def finish(connection: AsyncConnection, run_id: UUID, problem: str = "") -> None:
    values = {"run_id": run_id, "status": "failed" if problem else "done", "problem": problem}
    await connection.execute(text(FINISH), values)


async def forget_old(connection: AsyncConnection) -> None:
    await connection.execute(text(FORGET_OLD), {"keep_days": KEEP_DAYS})
