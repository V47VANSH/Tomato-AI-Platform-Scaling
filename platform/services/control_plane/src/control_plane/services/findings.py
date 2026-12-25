"""What the guardrails found, how often that was wrong, and past texts to try new checks on."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel

from control_plane.domain.problems import NotFound
from control_plane.domain.reports import Span, choose_window
from control_plane.repositories import findings as rows
from control_plane.repositories.findings import FalseAlarms, Finding
from control_plane.services.kept import find_closed_applications, find_oldest_text
from control_plane.services.reports import open_traces
from control_plane.services.visit import Visit


class Findings(BaseModel):
    found: list[Finding]
    false_alarms: list[FalseAlarms]


class PastText(BaseModel):
    role: str  # "user", "tool" and so on, "answer", or "call" for what a model wanted to give to a tool
    text: str


class PastRequest(BaseModel):
    request_id: UUID
    texts: list[PastText]


async def show_findings(visit: Visit, span: Span, names: dict[UUID, str] | None = None) -> Findings:
    """names: the teams to look at, on a page about several. Without it, only the team of this visit."""
    begin = choose_window(span, datetime.now(UTC)).begin
    teams = [visit.team_id] if names is None else list(names)
    async with open_traces(visit) as connection:
        found = await rows.read_findings(connection, begin, teams, names or {})
    return Findings(found=found, false_alarms=await rows.read_false_alarms(visit.connection, begin, teams))


async def mark_false_alarm(visit: Visit, request_id: UUID, policy_id: UUID) -> None:
    async with open_traces(visit) as connection:
        if not await rows.has_finding(connection, visit.team_id, request_id, policy_id):
            raise NotFound("This policy found nothing in this request.")
    if await rows.mark(visit.connection, visit.team_id, request_id, policy_id, visit.person.id):
        after = {"policy_id": str(policy_id)}
        await visit.record("guardrail.false_alarm_marked", "traces", request_id, after=after)


async def unmark_false_alarm(visit: Visit, request_id: UUID, policy_id: UUID) -> None:
    if await rows.unmark(visit.connection, visit.team_id, request_id, policy_id):
        before = {"policy_id": str(policy_id)}
        await visit.record("guardrail.false_alarm_unmarked", "traces", request_id, before=before)


async def read_past_requests(visit: Visit) -> list[PastRequest]:
    """The newest requests of the team. That somebody took them stands in the audit log, as if they had read them."""
    oldest, closed = await find_oldest_text(visit), await find_closed_applications(visit)
    async with open_traces(visit) as connection:
        kept = await rows.read_recent_texts(connection, visit.team_id, oldest, closed)
    await visit.record("message.read_many", "traces", visit.team_id, after={"requests": len(kept)})
    return [
        PastRequest(request_id=request_id, texts=[*texts_of_question(question), *texts_of_answer(answer)])
        for request_id, question, answer in kept
    ]


def texts_of_question(question: object) -> Iterator[PastText]:
    """A caller can send anything, so nothing about the form is taken for granted."""
    messages = question.get("messages") if isinstance(question, dict) else None
    for message in messages if isinstance(messages, list) else []:
        content = message.get("content") if isinstance(message, dict) else None
        parts = content if isinstance(content, list) else [content]
        for part in parts:
            text = part.get("text") if isinstance(part, dict) else part
            if isinstance(text, str) and text:
                yield PastText(role=str(message.get("role")), text=text)


def texts_of_answer(answer: object) -> Iterator[PastText]:
    if not isinstance(answer, dict):
        return
    for name, role in (("content", "answer"), ("tool_calls", "call")):
        if isinstance(answer.get(name), str) and answer[name]:
            yield PastText(role=role, text=answer[name])
