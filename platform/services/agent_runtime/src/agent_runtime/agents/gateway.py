"""How an agent reaches models and tools: through the same two gateways as everybody, with a pass of its own.

So its limits, its access lists, all guardrails and the traces are those of any other caller, and nothing here can go
round them (docs/decisions/0059-agents-are-applications-v1.md).
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from agent_runtime.agents.storage import Message, Run

RENEW_BEFORE = timedelta(minutes=2)  # a pass counts when a call begins, and calls do not begin at its last second
LONGEST_ANSWER_SECONDS = 600
LONGEST_PATIENCE_SECONDS = 20  # with "try again in ... seconds"
MOST_TRIES = 3


class Refused(Exception):
    """The gateway says no, or is not there. The text is for people."""


@dataclass(frozen=True)
class ModelAnswer:
    message: Message
    model: str
    tokens: int
    request_id: UUID | None


@dataclass(frozen=True)
class ToolDescription:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class ToolAnswer:
    text: str
    is_error: bool
    request_id: UUID | None = None
    waiting_call: UUID | None = None  # a person must allow it first


class Pass(BaseModel):
    secret: str
    ends_at: AwareDatetime


class Function(BaseModel):
    name: str
    arguments: str = "{}"


class ToolCall(BaseModel, extra="allow"):  # some models need their own notes back
    id: str
    function: Function


class Said(BaseModel):
    content: str | None = None
    tool_calls: list[ToolCall] | None = None


class Choice(BaseModel):
    message: Said
    finish_reason: str | None = None


class Usage(BaseModel):
    total_tokens: int = 0


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1)
    usage: Usage = Usage()


@dataclass
class Passes:
    """They come from the control plane, and last five minutes. Then the gateways ask it again who may still do what."""

    control_plane: httpx2.AsyncClient
    token: str
    _known: dict[tuple[UUID, UUID | None, UUID], Pass] = field(default_factory=dict)

    async def get(self, run: Run) -> str:
        now, who = datetime.now(UTC), (run.agent_id, run.person_id, run.asked_by_team)
        known = self._known.get(who)
        if known is None or known.ends_at - RENEW_BEFORE < now:
            self._known = {key: one for key, one in self._known.items() if one.ends_at > now}
            known = self._known[who] = await self._ask(run)
        return known.secret

    async def _ask(self, run: Run) -> Pass:
        form = {
            "agent_id": str(run.agent_id),
            "person_id": None if run.person_id is None else str(run.person_id),
            "team_id": str(run.asked_by_team),
        }
        try:
            answer = await self.control_plane.post(
                "/internal/agent-passes", json=form, headers={"Authorization": f"Bearer {self.token}"}
            )
            answer.raise_for_status()
        except httpx2.HTTPError as error:
            raise Refused("The control plane gives this agent no pass at the moment. Please try again.") from error
        return Pass.model_validate_json(answer.content)


class Gateway:
    def __init__(self, models: httpx2.AsyncClient, tools: httpx2.AsyncClient, passes: Passes) -> None:
        """models, tools: clients whose base addresses are those of the two gateways."""
        self._models = models
        self._tools = tools
        self._passes = passes

    async def ask_model(self, run: Run, messages: Sequence[Message], tools: Sequence[dict[str, Any]]) -> ModelAnswer:
        question: dict[str, Any] = {"model": run.model, "messages": list(messages)}
        if tools:
            question["tools"] = list(tools)
        answer = await self._post(self._models, "/v1/chat/completions", run, question)
        if answer.status_code != httpx2.codes.OK:
            raise Refused(read_problem(answer))
        try:
            completion = Completion.model_validate_json(answer.content)
        except ValidationError as error:
            raise Refused("The answer of the model could not be read.") from error
        said = completion.choices[0].message
        message: Message = {"role": "assistant", "content": said.content}
        if said.tool_calls:
            message["tool_calls"] = [{"type": "function", **call.model_dump()} for call in said.tool_calls]
        return ModelAnswer(
            message=message,
            model=answer.headers.get("X-Tomato-Model", run.model),
            tokens=completion.usage.total_tokens,
            request_id=read_id(answer.headers.get("X-Request-Id")),
        )

    async def list_tools(self, run: Run, server: str) -> list[ToolDescription]:
        """Only those that both the agent and the person may use. The gateway decides that."""
        answer = await self._post(self._tools, f"/mcp/{server}", run, speak("tools/list", {}))
        if answer.status_code in (httpx2.codes.FORBIDDEN, httpx2.codes.NOT_FOUND):
            return []
        if answer.status_code != httpx2.codes.OK:
            raise Refused(read_problem(answer))
        return [
            ToolDescription(tool["name"], tool.get("description", ""), tool["inputSchema"])
            for tool in answer.json().get("result", {}).get("tools", [])
        ]

    async def call_tool(self, run: Run, server: str, tool: str, arguments: dict[str, Any]) -> ToolAnswer:
        """What went wrong is an answer too: a model can read it, and then do something else."""
        question = speak("tools/call", {"name": tool, "arguments": arguments})
        answer = await self._post(self._tools, f"/mcp/{server}", run, question)
        if answer.status_code != httpx2.codes.OK:
            return ToolAnswer(read_problem(answer), is_error=True)
        body = answer.json()
        if "result" not in body:
            return ToolAnswer(str(body.get("error", {}).get("message", "This call failed.")), is_error=True)
        result = body["result"]
        about = result.get("_meta") or {}
        return ToolAnswer(
            text=write_result(result),
            is_error=bool(result.get("isError")),
            request_id=read_id(about.get("tomato/request_id")),
            waiting_call=read_id(about.get("tomato/waiting_call")),
        )

    async def _post(self, http: httpx2.AsyncClient, path: str, run: Run, body: dict[str, Any]) -> httpx2.Response:
        """Asks again only if the gateway has refused the request before it did anything."""
        for attempt in range(1, MOST_TRIES + 1):
            headers = {
                "Authorization": f"Bearer {await self._passes.get(run)}",
                "Accept": "application/json, text/event-stream",
                "X-Tomato-Session": str(run.session_id),
            }
            try:
                answer = await http.post(path, json=body, headers=headers)
            except httpx2.ConnectError as error:
                if attempt == MOST_TRIES:
                    raise Refused("The gateway cannot be reached at the moment.") from error
                await asyncio.sleep(attempt)
                continue
            except httpx2.HTTPError as error:
                raise Refused("The connection to the gateway broke. The last step may have happened or not.") from error
            wait = read_wait(answer)
            if wait is None or attempt == MOST_TRIES:
                return answer
            await asyncio.sleep(wait)
        raise AssertionError("the loop always returns or raises")


def speak(method: str, values: dict[str, Any]) -> dict[str, Any]:
    """One message of the protocol for tools."""
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": values}


def read_wait(answer: httpx2.Response) -> int | None:
    """None: waiting does not help, or takes too long."""
    if answer.status_code not in (httpx2.codes.TOO_MANY_REQUESTS, httpx2.codes.SERVICE_UNAVAILABLE):
        return None
    after = answer.headers.get("Retry-After", "")
    return int(after) if after.isdigit() and int(after) <= LONGEST_PATIENCE_SECONDS else None


def read_problem(answer: httpx2.Response) -> str:
    try:
        return str(answer.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return f"The gateway answered with status {answer.status_code}."


def read_id(content: str | None) -> UUID | None:
    try:
        return UUID(content or "")
    except ValueError:
        return None


def write_result(result: dict[str, Any]) -> str:
    """The texts in it. A picture or a file is only named: most models cannot take one here."""
    texts = []
    for part in result.get("content") or []:
        match part.get("type"):
            case "text":
                texts.append(part.get("text", ""))
            case "resource":
                texts.append(part.get("resource", {}).get("text", ""))
            case other:
                texts.append(f"[{other}]")
    return "\n".join(texts)
