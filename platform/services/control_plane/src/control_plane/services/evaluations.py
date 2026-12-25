"""Data sets, and starting and stopping a comparison. The work itself is done by the eval runner."""

from collections.abc import Sequence
from uuid import UUID

from pydantic import BaseModel

from control_plane.domain.evaluations import (
    MOST_ITEMS,
    MOST_OPEN_RUNS,
    NewDatasetItem,
    check_amount,
    check_items,
    check_variables,
)
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.repositories import evaluations as rows
from control_plane.repositories.evaluations import (
    Dataset,
    DatasetItem,
    EvaluatedItem,
    EvaluatedVariant,
    Evaluation,
)
from control_plane.services.visit import Visit


class DatasetInside(BaseModel):
    dataset: Dataset
    items: list[DatasetItem]


class EvaluationInside(BaseModel):
    evaluation: Evaluation
    variants: list[EvaluatedVariant]
    items: list[EvaluatedItem]  # at most 100: first those where one version was better than another


async def find_dataset(visit: Visit, dataset_id: UUID) -> Dataset:
    for dataset in await rows.list_datasets(visit.connection, visit.team_id):
        if dataset.id == dataset_id:
            return dataset
    raise NotFound("There is no such data set in this team.")


async def look_inside_dataset(visit: Visit, dataset_id: UUID) -> DatasetInside:
    dataset = await find_dataset(visit, dataset_id)
    return DatasetInside(dataset=dataset, items=await rows.list_items(visit.connection, visit.team_id, dataset_id))


async def add_dataset(visit: Visit, name: str, description: str) -> UUID:
    await check_name(visit, name)
    dataset_id = await rows.add_dataset(visit.connection, visit.team_id, visit.person.id, name, description)
    after = {"name": name, "description": description}
    await visit.record("dataset.created", "datasets", dataset_id, after=after)
    return dataset_id


async def change_dataset(visit: Visit, dataset_id: UUID, name: str, description: str) -> None:
    old = await find_dataset(visit, dataset_id)
    if name != old.name:
        await check_name(visit, name)
    await rows.change_dataset(visit.connection, visit.team_id, dataset_id, name, description)
    before, after = {"name": old.name, "description": old.description}, {"name": name, "description": description}
    await visit.record("dataset.changed", "datasets", dataset_id, before=before, after=after)


async def check_name(visit: Visit, name: str) -> None:
    if any(dataset.name == name for dataset in await rows.list_datasets(visit.connection, visit.team_id)):
        raise Conflict(f'This team already has a data set "{name}".')


async def remove_dataset(visit: Visit, dataset_id: UUID) -> None:
    """With all its questions and all comparisons on it."""
    old = await find_dataset(visit, dataset_id)
    await rows.remove_dataset(visit.connection, visit.team_id, dataset_id)
    await visit.record("dataset.removed", "datasets", dataset_id, before={"name": old.name, "items": old.items})


async def add_items(visit: Visit, dataset_id: UUID, items: Sequence[NewDatasetItem]) -> None:
    check_items(items)
    await rows.lock_dataset(visit.connection, visit.team_id, dataset_id)
    old = await find_dataset(visit, dataset_id)
    if old.items + len(items) > MOST_ITEMS:
        raise Invalid(f"A data set has at most {MOST_ITEMS} questions, and this one has {old.items} already.")
    await rows.add_items(visit.connection, visit.team_id, dataset_id, items)
    # Only how many: the questions can be about people, and the audit log is kept for long.
    before, after = {"name": old.name, "items": old.items}, {"name": old.name, "items": old.items + len(items)}
    await visit.record("dataset.items_added", "datasets", dataset_id, before=before, after=after)


async def remove_item(visit: Visit, dataset_id: UUID, item_id: UUID) -> None:
    """Its answers go too, so older comparisons are then about one question less, for all versions alike."""
    old = await find_dataset(visit, dataset_id)
    if not await rows.remove_item(visit.connection, visit.team_id, dataset_id, item_id):
        raise NotFound("There is no such question in this data set.")
    before, after = {"name": old.name, "items": old.items}, {"name": old.name, "items": old.items - 1}
    await visit.record("dataset.item_removed", "datasets", dataset_id, before=before, after=after)


async def start(
    visit: Visit, dataset_id: UUID, version_ids: Sequence[UUID], models: Sequence[str], judge_model: str | None
) -> UUID:
    """Each version answers each question with each model."""
    inside = await look_inside_dataset(visit, dataset_id)
    versions = await rows.find_versions(visit.connection, visit.team_id, version_ids)
    if len(versions) != len(version_ids):
        raise NotFound("There is no such version of a prompt in this team.")
    check_amount(len(inside.items), len(versions) * len(models))
    for version in versions:
        name = f"Version {version.number} of {version.prompt}"
        if not version.is_served:
            raise Invalid(f"{name} is too old. Give it a label first, such as “to-compare”.")
        check_variables(name, version.variables, inside.items)
    needs_judge = any(item.scorer == "judge" for item in inside.items)
    if needs_judge and judge_model is None:
        raise Invalid("Some questions need a judge. Please choose the model that judges.")
    if await rows.count_open_runs(visit.connection, visit.team_id) >= MOST_OPEN_RUNS:
        raise Conflict(f"{MOST_OPEN_RUNS} comparisons of this team are not finished yet. Please wait, or stop one.")
    run_id = await rows.add_run(
        visit.connection,
        visit.team_id,
        visit.person.id,
        dataset_id,
        version_ids,
        models,
        judge_model if needs_judge else None,
    )
    after = {
        "dataset": inside.dataset.name,
        "versions": [f"{version.prompt} {version.number}" for version in versions],
        "models": list(models),
        "answers": len(inside.items) * len(versions) * len(models),
    }
    await visit.record("evaluation.started", "eval_runs", run_id, after=after)
    return run_id


async def look_inside(visit: Visit, run_id: UUID) -> EvaluationInside:
    runs = await rows.list_runs(visit.connection, visit.team_id, run_id)
    if not runs:
        raise NotFound("There is no such comparison in this team.")
    return EvaluationInside(
        evaluation=runs[0],
        variants=await rows.list_variants(visit.connection, visit.team_id, run_id),
        items=await rows.list_answers(visit.connection, visit.team_id, run_id),
    )


async def stop(visit: Visit, run_id: UUID) -> None:
    """What was answered stays."""
    if not await rows.stop_run(visit.connection, visit.team_id, run_id):
        raise NotFound("There is no such comparison at work.")
    await visit.record("evaluation.stopped", "eval_runs", run_id)
