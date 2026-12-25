"""Data sets, comparisons and their results (docs/decisions/0066). The eval runner has its own SQL."""

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.evaluations import NewDatasetItem
from control_plane.domain.prompts import SERVED_VERSIONS, PromptVariable

SHOWN_ITEMS = 100  # of one comparison
LONGEST_SHOWN = 2000  # letters of an answer


class Dataset(BaseModel):
    id: UUID
    name: str
    description: str
    items: int
    created_by: str | None
    created_at: datetime


class DatasetItem(NewDatasetItem):
    id: UUID


class Evaluation(BaseModel):
    """One comparison."""

    id: UUID
    dataset_id: UUID
    dataset: str
    prompts: list[str]
    status: Literal["queued", "running", "done", "failed", "stopped"]
    problem: str
    judge_model: str | None
    requested_by: str | None
    created_at: datetime
    finished_at: datetime | None
    done: int  # answers so far
    expected: int  # answers in the end
    judge_cost_micro_inr: int


class EvaluatedVariant(BaseModel):
    """One version of a prompt with one model."""

    id: UUID
    prompt_id: UUID
    prompt: str
    version_id: UUID
    number: int
    model: str
    done: int
    right: int  # answers with the full score
    accuracy: float | None  # the average score. What failed counts as 0. None: nothing is done yet
    failed: int  # no answer, or no score
    usual_ms: int | None  # half of the answers were quicker
    slow_ms: int | None  # 95 of 100 were quicker
    cost_micro_inr: int  # of the answers, without the judge


class EvaluatedAnswer(BaseModel):
    variant_id: UUID
    answer: str
    score: float | None
    reason: str
    error: str
    latency_ms: int | None
    cost_micro_inr: int
    request_id: UUID | None


class EvaluatedItem(DatasetItem):
    answers: list[EvaluatedAnswer]


class VersionToCompare(BaseModel):
    id: UUID
    prompt: str
    number: int
    variables: list[PromptVariable]
    is_served: bool  # the gateways know it


LIST_DATASETS = """
SELECT id, name, description, control.name_of('person', created_by) AS created_by, created_at,
  (SELECT count(*) FROM control.dataset_items WHERE dataset_id = datasets.id) AS items
FROM control.datasets WHERE team_id = :team_id ORDER BY name
"""
ADD_DATASET = """
INSERT INTO control.datasets (team_id, name, description, created_by) VALUES (:team_id, :name, :description, :person_id)
RETURNING id
"""
CHANGE_DATASET = """
UPDATE control.datasets SET name = :name, description = :description WHERE id = :dataset_id AND team_id = :team_id
"""
REMOVE_DATASET = "DELETE FROM control.datasets WHERE id = :dataset_id AND team_id = :team_id"
# Two people who fill the same data set at once do it one after the other, so that it does not get too large.
LOCK_DATASET = "SELECT FROM control.datasets WHERE id = :dataset_id AND team_id = :team_id FOR UPDATE"

LIST_ITEMS = """
SELECT id, variables, message, expected, scorer FROM control.dataset_items
WHERE dataset_id = :dataset_id AND team_id = :team_id ORDER BY id
"""
ADD_ITEMS = """
INSERT INTO control.dataset_items (dataset_id, team_id, variables, message, expected, scorer)
SELECT :dataset_id, :team_id, items.variables, items.message, items.expected, items.scorer
FROM jsonb_to_recordset(cast(:items AS jsonb)) AS items (variables jsonb, message text, expected text, scorer text)
"""
REMOVE_ITEM = (
    "DELETE FROM control.dataset_items WHERE id = :item_id AND dataset_id = :dataset_id AND team_id = :team_id"
)

FIND_VERSIONS = f"""
SELECT versions.id, prompts.name AS prompt, versions.number, versions.variables,
  EXISTS (SELECT FROM control.prompt_labels WHERE version_id = versions.id) OR versions.number > (
    SELECT max(number) FROM control.prompt_versions AS others WHERE others.prompt_id = versions.prompt_id
  ) - {SERVED_VERSIONS} AS is_served
FROM control.prompt_versions AS versions JOIN control.prompts ON prompts.id = versions.prompt_id
WHERE versions.id = ANY (:version_ids) AND versions.team_id = :team_id
"""  # noqa: S608  only a number of ours
COUNT_OPEN = "SELECT count(*) FROM control.eval_runs WHERE team_id = :team_id AND status IN ('queued', 'running')"
ADD_RUN = """
INSERT INTO control.eval_runs (team_id, dataset_id, judge_model, requested_by)
VALUES (:team_id, :dataset_id, :judge_model, :person_id) RETURNING id
"""
ADD_VARIANTS = """
INSERT INTO control.eval_variants (run_id, team_id, prompt_version_id, model)
SELECT :run_id, :team_id, version_id, model
FROM unnest(cast(:version_ids AS uuid[])) AS version_id CROSS JOIN unnest(cast(:models AS text[])) AS model
"""
STOP_RUN = """
UPDATE control.eval_runs SET status = 'stopped', finished_at = now()
WHERE id = :run_id AND team_id = :team_id AND status IN ('queued', 'running')
"""

# A question that was removed since then is in no count: its answers went with it.
LIST_RUNS = """
SELECT runs.id, runs.dataset_id, datasets.name AS dataset, runs.status, runs.problem, runs.judge_model,
  control.name_of('person', runs.requested_by) AS requested_by, runs.created_at, runs.finished_at,
  variants.prompts, done.answers AS done, done.judge_cost AS judge_cost_micro_inr, variants.number * (
    SELECT count(*) FROM control.dataset_items AS items
    WHERE items.dataset_id = runs.dataset_id AND items.created_at <= runs.created_at
  ) AS expected
FROM control.eval_runs AS runs
JOIN control.datasets ON datasets.id = runs.dataset_id
CROSS JOIN LATERAL (
  SELECT count(*) AS number, coalesce(array_agg(DISTINCT prompts.name), '{}') AS prompts
  FROM control.eval_variants
  JOIN control.prompt_versions AS versions ON versions.id = eval_variants.prompt_version_id
  JOIN control.prompts ON prompts.id = versions.prompt_id
  WHERE eval_variants.run_id = runs.id
) AS variants
CROSS JOIN LATERAL (
  SELECT count(*) AS answers, coalesce(sum(judge_cost_micro_inr), 0)::bigint AS judge_cost FROM control.eval_results
  WHERE variant_id IN (SELECT id FROM control.eval_variants WHERE run_id = runs.id)
) AS done
WHERE runs.team_id = :team_id AND runs.id = coalesce(:run_id, runs.id)
ORDER BY runs.created_at DESC LIMIT 100
"""
LIST_VARIANTS = """
SELECT variants.id, prompts.id AS prompt_id, prompts.name AS prompt, versions.id AS version_id, versions.number,
  variants.model, count(results.id) AS done, count(*) FILTER (WHERE results.score = 1) AS right,
  avg(coalesce(results.score, 0)) FILTER (WHERE results.id IS NOT NULL)::float AS accuracy,
  count(*) FILTER (WHERE results.error <> '') AS failed,
  round(percentile_cont(0.5) WITHIN GROUP (ORDER BY results.latency_ms))::integer AS usual_ms,
  round(percentile_cont(0.95) WITHIN GROUP (ORDER BY results.latency_ms))::integer AS slow_ms,
  coalesce(sum(results.cost_micro_inr), 0)::bigint AS cost_micro_inr
FROM control.eval_variants AS variants
JOIN control.prompt_versions AS versions ON versions.id = variants.prompt_version_id
JOIN control.prompts ON prompts.id = versions.prompt_id
LEFT JOIN control.eval_results AS results ON results.variant_id = variants.id
WHERE variants.run_id = :run_id AND variants.team_id = :team_id
GROUP BY variants.id, prompts.id, versions.id
ORDER BY prompts.name, versions.number, variants.model
"""
# First where one was better than another: that is what somebody wants to read. Then what went wrong everywhere.
LIST_ANSWERS = f"""
SELECT items.id, items.variables, items.message, items.expected, items.scorer,
  jsonb_agg(jsonb_build_object(
    'variant_id', results.variant_id, 'answer', left(results.answer, {LONGEST_SHOWN}), 'score', results.score,
    'reason', results.reason, 'error', results.error, 'latency_ms', results.latency_ms,
    'cost_micro_inr', results.cost_micro_inr, 'request_id', results.request_id
  )) AS answers
FROM control.eval_results AS results
JOIN control.dataset_items AS items ON items.id = results.item_id
WHERE results.variant_id IN (SELECT id FROM control.eval_variants WHERE run_id = :run_id AND team_id = :team_id)
GROUP BY items.id
ORDER BY min(coalesce(results.score, 0)) = max(coalesce(results.score, 0)), avg(coalesce(results.score, 0)), items.id
LIMIT {SHOWN_ITEMS}
"""  # noqa: S608  only numbers of ours


async def list_datasets(connection: AsyncConnection, team_id: UUID) -> list[Dataset]:
    rows = await connection.execute(text(LIST_DATASETS), {"team_id": team_id})
    return [Dataset(**row) for row in rows.mappings()]


async def add_dataset(connection: AsyncConnection, team_id: UUID, person_id: UUID, name: str, description: str) -> UUID:
    values = {"team_id": team_id, "person_id": person_id, "name": name, "description": description}
    dataset_id: UUID = (await connection.execute(text(ADD_DATASET), values)).scalar_one()
    return dataset_id


async def change_dataset(
    connection: AsyncConnection, team_id: UUID, dataset_id: UUID, name: str, description: str
) -> None:
    values = {"team_id": team_id, "dataset_id": dataset_id, "name": name, "description": description}
    await connection.execute(text(CHANGE_DATASET), values)


async def remove_dataset(connection: AsyncConnection, team_id: UUID, dataset_id: UUID) -> None:
    await connection.execute(text(REMOVE_DATASET), {"team_id": team_id, "dataset_id": dataset_id})


async def list_items(connection: AsyncConnection, team_id: UUID, dataset_id: UUID) -> list[DatasetItem]:
    rows = await connection.execute(text(LIST_ITEMS), {"team_id": team_id, "dataset_id": dataset_id})
    return [DatasetItem(**row) for row in rows.mappings()]


async def lock_dataset(connection: AsyncConnection, team_id: UUID, dataset_id: UUID) -> None:
    await connection.execute(text(LOCK_DATASET), {"team_id": team_id, "dataset_id": dataset_id})


async def add_items(
    connection: AsyncConnection, team_id: UUID, dataset_id: UUID, items: Sequence[NewDatasetItem]
) -> None:
    written = json.dumps([item.model_dump() for item in items])
    await connection.execute(text(ADD_ITEMS), {"team_id": team_id, "dataset_id": dataset_id, "items": written})


async def remove_item(connection: AsyncConnection, team_id: UUID, dataset_id: UUID, item_id: UUID) -> bool:
    values = {"team_id": team_id, "dataset_id": dataset_id, "item_id": item_id}
    return (await connection.execute(text(REMOVE_ITEM), values)).rowcount == 1


async def find_versions(
    connection: AsyncConnection, team_id: UUID, version_ids: Sequence[UUID]
) -> list[VersionToCompare]:
    rows = await connection.execute(text(FIND_VERSIONS), {"team_id": team_id, "version_ids": list(version_ids)})
    return [VersionToCompare(**row) for row in rows.mappings()]


async def count_open_runs(connection: AsyncConnection, team_id: UUID) -> int:
    number: int = (await connection.execute(text(COUNT_OPEN), {"team_id": team_id})).scalar_one()
    return number


async def add_run(
    connection: AsyncConnection,
    team_id: UUID,
    person_id: UUID,
    dataset_id: UUID,
    version_ids: Sequence[UUID],
    models: Sequence[str],
    judge_model: str | None,
) -> UUID:
    values = {"team_id": team_id, "person_id": person_id, "dataset_id": dataset_id, "judge_model": judge_model}
    run_id: UUID = (await connection.execute(text(ADD_RUN), values)).scalar_one()
    variants = {"run_id": run_id, "team_id": team_id, "version_ids": list(version_ids), "models": list(models)}
    await connection.execute(text(ADD_VARIANTS), variants)
    return run_id


async def stop_run(connection: AsyncConnection, team_id: UUID, run_id: UUID) -> bool:
    values = {"team_id": team_id, "run_id": run_id}
    return (await connection.execute(text(STOP_RUN), values)).rowcount == 1


async def list_runs(connection: AsyncConnection, team_id: UUID, run_id: UUID | None = None) -> list[Evaluation]:
    """run_id: only this one."""
    rows = await connection.execute(text(LIST_RUNS), {"team_id": team_id, "run_id": run_id})
    return [Evaluation(**row) for row in rows.mappings()]


async def list_variants(connection: AsyncConnection, team_id: UUID, run_id: UUID) -> list[EvaluatedVariant]:
    rows = await connection.execute(text(LIST_VARIANTS), {"team_id": team_id, "run_id": run_id})
    return [EvaluatedVariant(**row) for row in rows.mappings()]


async def list_answers(connection: AsyncConnection, team_id: UUID, run_id: UUID) -> list[EvaluatedItem]:
    rows = await connection.execute(text(LIST_ANSWERS), {"team_id": team_id, "run_id": run_id})
    return [EvaluatedItem(**row) for row in rows.mappings()]


# For the eval runner, which gets a pass for whoever has started a comparison.
FIND_REQUESTER = "SELECT requested_by, team_id FROM control.eval_runs WHERE id = :run_id AND status = 'running'"


async def find_requester(connection: AsyncConnection, run_id: UUID) -> tuple[UUID, UUID] | None:
    """The person and their team. None: there is no such comparison at work."""
    row = (await connection.execute(text(FIND_REQUESTER), {"run_id": run_id})).one_or_none()
    return None if row is None else (row.requested_by, row.team_id)
