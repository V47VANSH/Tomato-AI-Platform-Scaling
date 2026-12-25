"""Tools made out of an OpenAPI document."""

import json

import pytest
from control_plane.domain.openapi import read_service
from control_plane.domain.problems import Invalid
from control_plane.services.catalog import read_known_tool_servers

SHOP = """
openapi: 3.1.0
info: {title: Shop, version: 2026-12-25}
servers: [{url: https://shop.example/v2/}]
paths:
  /orders/{order_id}:
    parameters:
      - {name: order_id, in: path, required: true, description: Like TF-1, schema: {type: string}}
    get:
      operationId: getOrder
      summary: Finds one order
      parameters:
        - {name: fields, in: query, schema: {type: array, items: {type: string}}}
        - {name: X-Trace, in: header, schema: {type: string}}
    delete: {description: Removes it}
  /orders:
    post:
      requestBody: {$ref: "#/components/requestBodies/Order"}
  /pictures:
    post:
      requestBody: {required: true, content: {image/png: {}}}
components:
  requestBodies:
    Order: {required: true, content: {application/json: {schema: {$ref: "#/components/schemas/Order"}}}}
  schemas:
    Order: {type: object, properties: {dish: {type: string}, follows: {$ref: "#/components/schemas/Order"}}}
"""


def test_every_operation_becomes_a_tool() -> None:
    service = read_service(SHOP)
    assert service.address == "https://shop.example/v2"
    assert service.left_out == ["POST /pictures"]  # no model can write a picture
    remove, look_up, add = service.tools
    assert (remove.name, remove.effect, remove.description) == ("delete_orders_order_id", "destroy", "Removes it")

    assert (look_up.name, look_up.effect, look_up.description) == ("getOrder", "read", "Finds one order")
    assert look_up.call is not None
    assert look_up.call.model_dump() == {"method": "GET", "path": "/orders/{order_id}", "query": ["fields"]}
    assert look_up.input_schema["required"] == ["order_id"]
    assert look_up.input_schema["properties"]["order_id"] == {"description": "Like TF-1", "type": "string"}

    # An order inside itself ends as "anything".
    order = {"type": "object", "properties": {"dish": {"type": "string"}, "follows": {}}}
    assert (add.name, add.effect) == ("post_orders", "write")
    assert add.input_schema == {"type": "object", "properties": {"body": order}, "required": ["body"]}


def paths(**operation: object) -> str:
    return json.dumps({"openapi": "3.0.3", "paths": {"/a/{id}": {"get": operation}}})


@pytest.mark.parametrize(
    ("document", "reason"),
    [
        ("{", "neither JSON nor YAML"),
        ("a: b: c", "neither JSON nor YAML"),
        ("[" * 100_000, "neither JSON nor YAML"),
        ("swagger: '2.0'", "no OpenAPI document of version 3"),
        ("openapi: 3.0.0", '"paths" is missing'),
        ('{"openapi": "3.0.0", "paths": {"/a": 5}}', "no address"),
        (paths(), "no address"),  # nobody says what {id} is
        (paths(parameters=[{"$ref": "https://evil.example/x"}]), "no address"),
        (paths(parameters=[{"$ref": "#/paths"}, 7]), "no address"),
    ],
)
def test_documents_that_are_of_no_use(document: str, reason: str) -> None:
    with pytest.raises(Invalid, match=reason):
        read_service(document)


def test_a_short_document_that_stands_for_an_endless_one() -> None:
    """Each line has the one before it ten times. Written out, that is a text of ten thousand million words."""
    lines = ["openapi: 3.1.0", "a0: &a0 {x: laugh}"]
    lines += [f"a{one}: &a{one} [{', '.join([f'*a{one - 1}'] * 10)}]" for one in range(1, 11)]
    lines += ["paths: {/a: {get: {description: *a10, parameters: [{name: q, in: query, schema: {enum: *a10}}]}}}"]
    with pytest.raises(Invalid):
        read_service("\n".join(lines))


def test_the_list_of_known_servers() -> None:
    servers = read_known_tool_servers()
    assert len({server.id for server in servers}) == len(servers) > 20
    assert all(server.url.startswith("https://") and server.page.startswith("https://") for server in servers)
