"""Takes one comparison after the other, and asks its questions."""

import asyncio
import logging
from collections.abc import Iterator

from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.ask_gateway import Refused
from tomato_common.redaction import Redactor

from eval_runner import storage
from eval_runner.gateway import Answer, CannotGoOn, Gateway
from eval_runner.scoring import NoScore, ask_judge, compare_fields, compare_texts, read_verdict
from eval_runner.storage import Result, Run, Task

logger = logging.getLogger(__name__)

QUESTIONS_AT_ONCE = 4  # of one comparison
REST_SECONDS = 1.0  # between two looks at an empty queue
LONGER_REST_SECONDS = 5.0  # after a failure of something else, such as the database
ALIVE_EVERY_SECONDS = 2  # so soon a stopped comparison ends
TIDY_EVERY_SECONDS = 3600
LONGEST_KEPT = 20_000  # letters of an answer


class Runner:
    def __init__(self, database: AsyncEngine, gateway: Gateway) -> None:
        self._database = database
        self._gateway = gateway
        self._redactor = Redactor()

    async def run(self) -> None:
        """Until it is cancelled. A comparison that is interrupted goes on in a minute, where it was."""
        while True:
            try:
                rest = 0.0 if await self.take_one() else REST_SECONDS
            except Exception:
                logger.exception("a comparison has ended badly")
                rest = LONGER_REST_SECONDS
            await asyncio.sleep(rest)

    async def tidy_up(self) -> None:
        """Until it is cancelled."""
        while True:
            try:
                async with self._database.begin() as connection:
                    await storage.forget_old(connection)
            except Exception:
                logger.exception("old comparisons could not be removed")
            await asyncio.sleep(TIDY_EVERY_SECONDS)

    async def take_one(self) -> bool:
        """False: nothing waits."""
        async with self._database.begin() as connection:
            run = await storage.take_run(connection)
        if run is None:
            return False
        work = asyncio.create_task(self._work_on(run))
        watching = asyncio.create_task(self._watch(run, work))
        try:
            await work
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():  # type: ignore[union-attr]  # we are told to stop, not only this run
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
                raise
        finally:
            watching.cancel()
        logger.info("a comparison has come to an end", extra={"run_id": str(run.id), "team_id": str(run.team_id)})
        return True

    async def _watch(self, run: Run, work: asyncio.Task[None]) -> None:
        """Say that it is still at work, and end it if somebody has stopped it."""
        while True:
            await asyncio.sleep(ALIVE_EVERY_SECONDS)
            try:
                async with self._database.begin() as connection:
                    goes_on = await storage.stay_alive(connection, run.id)
            except Exception:  # noqa: BLE001  the next time is good enough
                logger.warning("a comparison could not say that it is at work", extra={"run_id": str(run.id)})
                continue
            if not goes_on:
                work.cancel()
                return

    async def _work_on(self, run: Run) -> None:
        async with self._database.connect() as connection:
            tasks = await storage.list_tasks(connection, run.id)
        problem = ""
        try:
            async with asyncio.TaskGroup() as group:
                line = iter(tasks)  # all of them take the next question out of the same line
                for _ in range(QUESTIONS_AT_ONCE):
                    group.create_task(self._answer_all(run, line))
        except* CannotGoOn as group_of_errors:
            problem = str(group_of_errors.exceptions[0])
        async with self._database.begin() as connection:
            await storage.finish(connection, run.id, problem)

    async def _answer_all(self, run: Run, tasks: Iterator[Task]) -> None:
        for task in tasks:
            result = await self._answer(run, task)
            async with self._database.begin() as connection:
                await storage.add_result(connection, task, result)

    async def _answer(self, run: Run, task: Task) -> Result:
        prompt = {"name": task.prompt, "version": task.number, "variables": dict(task.variables)}
        messages = [{"role": "user", "content": task.message}] if task.message else []
        question = {"model": task.model, "messages": messages, "tomato": {"prompt": prompt}}
        try:
            answer = await self._gateway.ask(run.id, question)
        except Refused as refusal:
            return Result(error=str(refusal))
        return await self._score(run, task, answer)

    async def _score(self, run: Run, task: Task, answer: Answer) -> Result:
        judge_cost, error, score = 0, "", None
        try:
            if task.scorer == "exact":
                score = compare_texts(task.expected, answer.text)
            elif task.scorer == "json_fields":
                score = compare_fields(task.expected, answer.text)
            else:
                form = ask_judge(run.judge_model or "auto", task.variables, task.message, task.expected, answer.text)
                said = await self._gateway.ask(run.id, form)
                judge_cost = said.cost_micro_inr
                score = read_verdict(said.text)
        except NoScore as problem:
            error = str(problem)
        except Refused as refusal:
            error = f"The judge did not answer: {refusal}"
        return Result(
            answer=self._redactor.clean_text(answer.text)[:LONGEST_KEPT],
            score=None if score is None else round(score.value, 4),
            reason="" if score is None else self._redactor.clean_text(score.reason),
            error=error,
            latency_ms=answer.took_ms,
            cost_micro_inr=answer.cost_micro_inr,
            judge_cost_micro_inr=judge_cost,
            request_id=answer.request_id,
        )
