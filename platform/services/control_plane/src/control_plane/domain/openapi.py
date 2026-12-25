"""Make tools out of an OpenAPI document, which describes the addresses of an ordinary web service.

One operation becomes one tool. Its arguments are the values in the path and behind the "?", and
"body" for what is sent.
"""

import json
import re
from typing import Any

import yaml
from pydantic import BaseModel

from control_plane.domain.problems import Invalid
from control_plane.domain.tools import Effect, FoundTool, ServiceCall, sort_out

LONGEST_DOCUMENT = 1_000_000  # letters
MOST_PARTS = 5_000  # of one schema, with everything it refers to. A document of a page can describe one without an end
MOST_STEPS = 10  # from one "$ref" to the next

EFFECTS: dict[str, Effect] = {
    "get": "read",
    "post": "write",
    "put": "write",
    "patch": "write",
    "delete": "destroy",
}


class Service(BaseModel):
    address: str  # empty: the document does not say it
    tools: list[FoundTool]
    left_out: list[str]


class DoesNotFit(Exception):
    """This operation cannot be a tool."""


def read_service(text: str) -> Service:
    document = parse(text)
    tools: list[FoundTool] = []
    left_out: list[str] = []
    for path, item in document["paths"].items():
        for method in EFFECTS.keys() & (item.keys() if isinstance(item, dict) else ()):
            try:
                tools.append(make_tool(document, str(path), item, method))
            except (DoesNotFit, RecursionError):
                left_out.append(f"{method.upper()} {path}"[:128])
    tools.sort(key=lambda tool: tool.name)
    good, also_left_out = sort_out(tools)
    if not good:
        raise Invalid("There is no address in this document that we can use as a tool.")
    return Service(address=read_address(document), tools=good, left_out=[*left_out, *also_left_out])


def parse(text: str) -> dict[str, Any]:
    """JSON is a part of YAML, but the reader of JSON is a hundred times faster."""
    try:
        document = json.loads(text) if text.lstrip().startswith("{") else yaml.safe_load(text)
    except (ValueError, yaml.YAMLError, RecursionError) as error:
        raise Invalid("This is neither JSON nor YAML.") from error
    if not isinstance(document, dict) or not words(document.get("openapi")).startswith("3."):
        raise Invalid('This is no OpenAPI document of version 3. It begins with a line like "openapi: 3.1.0".')
    if not isinstance(document.get("paths"), dict):
        raise Invalid('It describes no address: "paths" is missing.')
    return document


def read_address(document: dict[str, Any]) -> str:
    servers = document.get("servers")
    first = servers[0] if isinstance(servers, list) and servers else None
    address = words(first.get("url")) if isinstance(first, dict) else ""
    return address.rstrip("/") if address.startswith(("https://", "http://")) and "{" not in address else ""


def make_tool(document: dict[str, Any], path: str, item: dict[str, Any], method: str) -> FoundTool:
    operation = as_object(item[method])
    properties: dict[str, Any] = {}
    required: list[str] = []
    query: list[str] = []
    for given in [*as_list(item.get("parameters")), *as_list(operation.get("parameters"))]:
        parameter = follow(document, given)
        name, place = words(parameter.get("name")), parameter.get("in")
        if place not in ("path", "query"):
            if parameter.get("required"):  # a header or a cookie, which no model should write
                raise DoesNotFit
            continue
        if name == "body":
            raise DoesNotFit
        schema = Copy(document).of(parameter.get("schema", {}))
        about = words(parameter.get("description"))
        properties[name] = {"description": about, **schema} if about else schema
        if place == "query" and name not in query:
            query.append(name)
        if (place == "path" or parameter.get("required")) and name not in required:
            required.append(name)
    if set(re.findall(r"\{([^}]*)\}", path)) != set(properties) - set(query) or not path.startswith("/"):
        raise DoesNotFit  # a place in the path that nobody describes
    add_body(document, operation, properties, required)
    return FoundTool(
        name=choose_name(operation, method, path),
        description="\n".join(filter(None, (words(operation.get(part)) for part in ("summary", "description")))),
        input_schema={"type": "object", "properties": properties, "required": required},
        effect=EFFECTS[method],
        call=ServiceCall(method=method.upper(), path=path, query=query),
    )


def add_body(
    document: dict[str, Any], operation: dict[str, Any], properties: dict[str, Any], required: list[str]
) -> None:
    if "requestBody" not in operation:
        return
    body = follow(document, operation["requestBody"])
    content = as_object(body.get("content")).get("application/json")
    if content is None:
        if body.get("required"):
            raise DoesNotFit  # a file, or a form
        return
    properties["body"] = Copy(document).of(as_object(content).get("schema", {}))
    if body.get("required"):
        required.append("body")


def choose_name(operation: dict[str, Any], method: str, path: str) -> str:
    """ "getOrder", or made from the address: "get_orders_order_id"."""
    name = words(operation.get("operationId")) or f"{method}_{path}"
    return re.sub(r"_*[^A-Za-z0-9_.-]+", "_", name).strip("_")[:128]


def follow(document: dict[str, Any], given: object) -> dict[str, Any]:
    """Go where a "$ref" points to, inside the same document."""
    part = as_object(given)
    for _ in range(MOST_STEPS):
        if "$ref" not in part:
            return part
        part = find(document, words(part["$ref"]))
    raise DoesNotFit


def find(document: dict[str, Any], place: str) -> dict[str, Any]:
    """place: like "#/components/schemas/Order"."""
    if not place.startswith("#/"):
        raise DoesNotFit  # in another document
    part = document
    for step in place[2:].split("/"):
        part = as_object(part.get(step.replace("~1", "/").replace("~0", "~")))
    return part


class Copy:
    """A schema with everything that it refers to, because a model gets nothing else to read."""

    def __init__(self, document: dict[str, Any]) -> None:
        self._document = document
        self._parts = 0

    def of(self, schema: object, inside: tuple[str, ...] = ()) -> dict[str, Any]:
        """inside: what it is a part of. Something inside itself, like an answer to an answer, ends as "anything"."""
        value = as_object(schema)
        place = value.get("$ref")
        if not isinstance(place, str):  # also a field that somebody has called "$ref"
            return {str(name): self._part(one, inside) for name, one in value.items()}
        return {} if place in inside else self.of(find(self._document, place), (*inside, place))

    def _part(self, value: object, inside: tuple[str, ...]) -> object:
        self._parts += 1
        if self._parts > MOST_PARTS:
            raise DoesNotFit
        if isinstance(value, dict):
            return self.of(value, inside)
        if isinstance(value, list):
            return [self._part(one, inside) for one in value]
        return value if isinstance(value, str | int | float | bool | None) else str(value)  # YAML also knows dates


def words(value: object) -> str:
    """Only what is a text already. In YAML a few letters can stand for something endless."""
    return value if isinstance(value, str) else ""


def as_object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DoesNotFit
    return value


def as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []
