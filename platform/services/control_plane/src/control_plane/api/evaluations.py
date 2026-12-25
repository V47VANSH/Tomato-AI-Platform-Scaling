"""Data sets with known answers, and comparisons of prompts and models on them."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.api.forms import Created, Name
from control_plane.api.service_access import ServiceAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.evaluations import MOST_ITEMS, MOST_MODELS, MOST_VERSIONS, NewDatasetItem
from control_plane.domain.passes import LASTS, PassKeys
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import NotFound, Unavailable
from control_plane.repositories import evaluations as rows
from control_plane.services import evaluations
from control_plane.services.evaluations import DatasetInside, EvaluationInside
from control_plane.services.visit import Visit


def check_each_once[Value](values: list[Value]) -> list[Value]:
    if len(values) != len(set(values)):
        raise ValueError("each one only once")
    return values


ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class DatasetForm(BaseModel):
    name: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class NewDatasetItems(BaseModel):
    items: Annotated[list[NewDatasetItem], Field(min_length=1, max_length=MOST_ITEMS)]


class NewEvaluation(BaseModel):
    dataset_id: UUID
    version_ids: Annotated[list[UUID], Field(min_length=1, max_length=MOST_VERSIONS), AfterValidator(check_each_once)]
    models: Annotated[list[ModelName], Field(min_length=1, max_length=MOST_MODELS), AfterValidator(check_each_once)]
    judge_model: ModelName | None = None  # needed if a question is scored by a judge


class RunAtWork(BaseModel):
    run_id: UUID


class EvaluationPass(BaseModel):
    secret: str
    ends_at: datetime


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["evaluations"])
    may_run = rules.may(Permission.EVALS_RUN)

    @router.get("/datasets")
    async def list_datasets(visit: Annotated[Visit, rules.may_belong]) -> list[rows.Dataset]:
        return await rows.list_datasets(visit.connection, visit.team_id)

    @router.post("/datasets", status_code=201)
    async def add_dataset(visit: Annotated[Visit, may_run], form: DatasetForm) -> Created:
        return Created(id=await evaluations.add_dataset(visit, form.name, form.description))

    @router.get("/datasets/{dataset_id}")
    async def show_dataset(visit: Annotated[Visit, rules.may_belong], dataset_id: UUID) -> DatasetInside:
        return await evaluations.look_inside_dataset(visit, dataset_id)

    @router.put("/datasets/{dataset_id}", status_code=204)
    async def change_dataset(visit: Annotated[Visit, may_run], dataset_id: UUID, form: DatasetForm) -> None:
        await evaluations.change_dataset(visit, dataset_id, form.name, form.description)

    @router.delete("/datasets/{dataset_id}", status_code=204)
    async def remove_dataset(visit: Annotated[Visit, may_run], dataset_id: UUID) -> None:
        await evaluations.remove_dataset(visit, dataset_id)

    @router.post("/datasets/{dataset_id}/items", status_code=204)
    async def add_dataset_items(visit: Annotated[Visit, may_run], dataset_id: UUID, form: NewDatasetItems) -> None:
        await evaluations.add_items(visit, dataset_id, form.items)

    @router.delete("/datasets/{dataset_id}/items/{item_id}", status_code=204)
    async def remove_dataset_item(visit: Annotated[Visit, may_run], dataset_id: UUID, item_id: UUID) -> None:
        await evaluations.remove_item(visit, dataset_id, item_id)

    @router.get("/evaluations")
    async def list_evaluations(visit: Annotated[Visit, rules.may_belong]) -> list[rows.Evaluation]:
        """The last hundred, the newest first."""
        return await rows.list_runs(visit.connection, visit.team_id)

    @router.post("/evaluations", status_code=201)
    async def start_evaluation(visit: Annotated[Visit, may_run], form: NewEvaluation) -> Created:
        """The results come later: read it again until it is done."""
        run_id = await evaluations.start(visit, form.dataset_id, form.version_ids, form.models, form.judge_model)
        return Created(id=run_id)

    @router.get("/evaluations/{run_id}")
    async def show_evaluation(visit: Annotated[Visit, rules.may_belong], run_id: UUID) -> EvaluationInside:
        return await evaluations.look_inside(visit, run_id)

    @router.post("/evaluations/{run_id}/stop", status_code=204)
    async def stop_evaluation(visit: Annotated[Visit, may_run], run_id: UUID) -> None:
        await evaluations.stop(visit, run_id)

    return router


def create_internal_router(keys: PassKeys, access: ServiceAccess, platform: AsyncEngine) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("eval_runner"))])

    @router.post("/internal/evaluation-passes")
    async def issue_evaluation_pass(form: RunAtWork) -> EvaluationPass:
        """For whoever has started this comparison, only while it runs. So the runner can speak for nobody else."""
        if not keys.can_sign:
            raise Unavailable("Comparisons are switched off. The control plane needs TOMATO_PASS_SIGNING_KEY for them.")
        async with platform.connect() as connection:
            who = await rows.find_requester(connection, form.run_id)
        if who is None:
            raise NotFound("There is no such comparison at work.")
        now = datetime.now(UTC)
        return EvaluationPass(secret=keys.issue_for_evaluation(*who, now), ends_at=now + LASTS)

    return router
