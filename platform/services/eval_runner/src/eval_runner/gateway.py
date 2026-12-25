"""Asks models through the gateway, like every team, in the name of whoever has started the comparison.

So their access, their limits and all guardrails count, and the times and the costs are the real ones.
"""

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2
from pydantic import AwareDatetime, BaseModel, Field, ValidationError
from tomato_common.ask_gateway import Refused, post_patiently, read_id, read_problem

RENEW_BEFORE = timedelta(minutes=2)
LONGEST_ANSWER_SECONDS = 300
LONGEST_WAIT_SECONDS = 60  # with "try again in ... seconds". Nobody waits for us
MOST_TRIES = 10


class CannotGoOn(Exception):
    """No question of this comparison can be asked any more. The text is for people."""


@dataclass(frozen=True)
class Answer:
    text: str
    took_ms: int  # the last try alone, without the time in which we were told to wait
    cost_micro_inr: int
    request_id: UUID | None


class Pass(BaseModel):
    secret: str
    ends_at: AwareDatetime


class Said(BaseModel):
    content: str | None = None


class Choice(BaseModel):
    message: Said


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1)


@dataclass
class Passes:
    """They come from the control plane, last five minutes, and there is one only while the comparison runs."""

    control_plane: httpx2.AsyncClient
    token: str
    _known: dict[UUID, Pass] = field(default_factory=dict)

    async def get(self, run_id: UUID) -> str:
        now = datetime.now(UTC)
        known = self._known.get(run_id)
        if known is None or known.ends_at - RENEW_BEFORE < now:
            self._known = {key: one for key, one in self._known.items() if one.ends_at > now}
            known = self._known[run_id] = await self._ask(run_id)
        return known.secret

    async def _ask(self, run_id: UUID) -> Pass:
        headers = {"Authorization": f"Bearer {self.token}"}
        try:
            answer = await self.control_plane.post(
                "/internal/evaluation-passes", json={"run_id": str(run_id)}, headers=headers
            )
            answer.raise_for_status()
        except httpx2.HTTPError as error:
            raise CannotGoOn("The control plane gives no pass for this comparison at the moment.") from error
        return Pass.model_validate_json(answer.content)


class Gateway:
    def __init__(self, http: httpx2.AsyncClient, passes: Passes) -> None:
        """http: a client whose base address is that of the gateway."""
        self._http = http
        self._passes = passes

    async def ask(self, run_id: UUID, question: dict[str, Any]) -> Answer:
        """Refused: this one question has no answer. CannotGoOn: neither will the next ones."""
        began = time.monotonic()

        async def make_headers() -> dict[str, str]:
            nonlocal began
            headers = {"Authorization": f"Bearer {await self._passes.get(run_id)}"}
            began = time.monotonic()
            return headers

        answer = await post_patiently(
            self._http,
            "/v1/chat/completions",
            question,
            make_headers,
            most_tries=MOST_TRIES,
            longest_wait_seconds=LONGEST_WAIT_SECONDS,
        )
        took_ms = round((time.monotonic() - began) * 1000)
        if answer.status_code == httpx2.codes.TOO_MANY_REQUESTS:
            words = "Comparisons use only the first 80 percent of a limit, so that your programs still have the rest."
            raise CannotGoOn(f"{read_problem(answer)} {words}")
        if answer.status_code == httpx2.codes.UNAUTHORIZED:
            raise CannotGoOn(read_problem(answer))
        if answer.status_code != httpx2.codes.OK:
            raise Refused(read_problem(answer))
        try:
            said = Completion.model_validate_json(answer.content).choices[0].message
        except ValidationError as error:
            raise Refused("The answer of the model could not be read.") from error
        return Answer(
            text=said.content or "",
            took_ms=took_ms,
            cost_micro_inr=int(answer.headers.get("X-Tomato-Cost-Micro-Inr", "0")),
            request_id=read_id(answer.headers.get("X-Request-Id")),
        )
