"""Every address that changes something is used once here, and each must leave its line in the audit log."""

import uuid
from collections.abc import Iterator
from typing import Any

from control_plane.api.person_access import list_addresses
from fastapi import FastAPI

from .calls import ask_gateway
from .console import PLATFORM, ConsoleForTests, Person
from .test_traces import add as add_traces
from .test_traces import trace
from .throwaway_server import Database

RUPEE = 1_000_000
TEAM = "/api/teams/{team}"


class Story:
    """Does one thing after the other, and compares what the audit log says about it."""

    def __init__(self, console: ConsoleForTests) -> None:
        self.console = console
        self.used: set[str] = set()
        self.boss = console.add_person("boss", PLATFORM, "Admin")
        self.approver = console.add_person("mina", PLATFORM, "Manager")
        self.maker = console.add_person("dev", PLATFORM, "Developer")

    def do(self, who: Person, address: str, form: object, *actions: str, **ids: object) -> dict[str, Any]:
        """address: "PUT /api/teams/{team}", and ids say what the names in it stand for."""
        before = len(self.read_log())
        method, path = address.split()
        for strange in strange_forms(form):  # first without success, so that nothing of it may stay
            status, answer = self.console.ask(who, method, path.format(**ids), strange)
            assert status == 422, (address, strange, answer)
        status, answer = self.console.ask(who, method, path.format(**ids), form)
        assert status in (200, 201, 204), (address, answer)
        assert self.read_log()[before:] == [(action, "person", str(who.id)) for action in actions], address
        self.used.add(address)
        return answer or {}

    def read_log(self) -> list[tuple[Any, ...]]:
        """What was done, and by whom, the oldest line first."""
        with self.console.database.transaction("control_platform") as platform:
            return platform.execute("SELECT action, actor_kind, actor_id FROM audit.audit_log ORDER BY id").fetchall()


ADD_WAITING_REFUND = """
WITH customer AS (INSERT INTO demo.customers (name, visitor) VALUES ('Ravi', 'x') RETURNING id),
ordered AS (
  INSERT INTO demo.orders (customer_id, number, restaurant, status, ordered_at, delivered_at)
  SELECT id, 'TOM-' || right(id::text, 12), 'Dosa Point', 'delivered', now(), now()
  FROM customer RETURNING id, customer_id
),
item AS (INSERT INTO demo.order_items (order_id, name, price_micro_inr) SELECT id, 'Dosa', 1000000 FROM ordered)
INSERT INTO demo.refunds (team_id, agent_id, customer_id, order_id, amount_micro_inr, problem, words, status, why)
SELECT agents.team_id, agents.id, ordered.customer_id, ordered.id, 1000000, 'cold', '', 'waiting', ''
FROM control.agents, ordered WHERE agents.team_id = %s LIMIT 1 RETURNING id
"""


def strange_forms(form: object) -> Iterator[Any]:
    """The same form several times, each with the letter that Postgres cannot store in another one of its texts."""
    if isinstance(form, str):
        yield f"{form[:1]}\0{form[1:]}"
    elif isinstance(form, list):
        for place, part in enumerate(form):
            yield from ([*form[:place], strange, *form[place + 1 :]] for strange in strange_forms(part))
    elif isinstance(form, dict):
        for name, part in form.items():
            if name != "password":  # it goes to the login service, which takes every letter
                yield from (form | {name: strange} for strange in strange_forms(part))


def accounts(story: Story) -> Person:
    """Return somebody who has chosen a password of their own."""
    console, boss = story.console, story.boss
    email = f"{uuid.uuid4().hex}@tomato.example"
    made = story.do(boss, "POST /api/platform/accounts", {"email": email, "name": "Asha"}, "user.created")
    account = "POST /api/platform/accounts/{person}"
    story.do(boss, f"{account}/disable", None, "user.disabled", person=made["person_id"])
    story.do(boss, f"{account}/enable", None, "user.enabled", person=made["person_id"])
    new = story.do(boss, f"{account}/new-password", None, "user.password_replaced", person=made["person_id"])
    asha = console.sign_in_with(email, new["temporary_password"])
    story.do(asha, "POST /api/me/password", {"password": "chosen-by-myself"}, "user.password_changed")
    story.do(asha, "POST /api/me/sign-out", None, "user.signed_out")
    return console.sign_in_with(email, "chosen-by-myself")


def a_team(story: Story, asha: Person) -> str:
    """Return a new team with this admin."""
    boss, team = story.boss, "PUT /api/platform/teams/{team}"
    form = {"slug": f"t-{uuid.uuid4().hex[:8]}", "name": "Dining"}
    made = story.do(boss, "POST /api/platform/teams", form, "team.created")["id"]
    story.do(boss, team, {"name": "Eating out", "is_disabled": False}, "team.changed", team=made)
    story.do(boss, f"{team}/admins/{{person}}", None, "member.admin_assigned", team=made, person=asha.id)
    story.do(boss, f"{team}/caps/{{period}}", {"cap_micro_inr": 9 * RUPEE}, "budget.cap_set", team=made, period="month")
    return str(made)


def people_and_roles(story: Story, asha: Person, team: str) -> None:
    ravi = story.console.add_person("ravi")
    form = {"name": "Night shift", "permissions": ["usage.read"]}
    role = story.do(asha, f"POST {TEAM}/roles", form, "role.created", team=team)["id"]
    viewer = str(story.console.find_role(uuid.UUID(team), "Viewer"))
    story.do(asha, f"POST {TEAM}/members", {"email": ravi.email, "role_id": viewer}, "member.added", team=team)
    member = {"team": team, "person": ravi.id}
    story.do(asha, f"PUT {TEAM}/members/{{person}}", {"role_id": role}, "member.role_changed", **member)
    story.do(asha, f"DELETE {TEAM}/members/{{person}}", None, "member.removed", **member)
    story.do(asha, f"PUT {TEAM}/roles/{{role}}", form | {"permissions": []}, "role.changed", team=team, role=role)
    story.do(asha, f"DELETE {TEAM}/roles/{{role}}", None, "role.removed", team=team, role=role)


def keys(story: Story, asha: Person, team: str) -> None:
    viewer = str(story.console.find_role(uuid.UUID(team), "Viewer"))
    about = {"name": "support-chat", "description": "Answers customers"}
    chat = story.do(asha, f"POST {TEAM}/applications", about, "application.created", team=team)["id"]
    off = {
        "description": "Answers customers",
        "owner_id": str(asha.id),
        "is_disabled": True,
        "is_limited": False,
        "data_level": None,
    }
    address = f"PUT {TEAM}/applications/{{application}}"
    story.do(asha, address, off, "application.changed", team=team, application=chat)
    story.do(asha, address, off | {"is_disabled": False}, "application.changed", team=team, application=chat)
    texts = {"keeps_texts": False, "text_readers": "owner"}
    of_chat = f"PUT {TEAM}/kept/applications/{{application}}"
    story.do(asha, of_chat, texts, "application.texts_changed", team=team, application=chat)
    story.do(asha, f"PUT {TEAM}/kept", {"text_days": 3}, "team.text_days_changed", team=team)
    careful = {"enabled": True, "similarity_threshold": 0.95, "ttl_seconds": 600}
    story.do(asha, f"PUT {TEAM}/cache", careful, "team.cache_changed", team=team)
    story.do(asha, f"DELETE {TEAM}/cache/entries", None, "team.cache_emptied", team=team)
    file = {"settings": {"text_days": 4, "applications": [{"name": "support-chat", **texts, "description": "Chats"}]}}
    story.do(asha, f"POST {TEAM}/settings-file/check", file, team=team)
    changes = ("application.changed", "team.text_days_changed")
    story.do(asha, f"POST {TEAM}/settings-file", file, *changes, team=team)
    form = {"name": "Chat", "application_id": chat, "environment": "production", "role_id": viewer}
    key = story.do(asha, f"POST {TEAM}/keys", form, "key.created", team=team)["id"]
    story.do(asha, f"PUT {TEAM}/keys/{{key}}", {"name": "Chat", "rpm_limit": 5}, "key.changed", team=team, key=key)
    new = story.do(
        asha, f"POST {TEAM}/keys/{{key}}/renewals", {"hours": 1}, "key.created", "key.renewed", team=team, key=key
    )["id"]
    story.do(asha, f"DELETE {TEAM}/keys/{{key}}", None, "key.revoked", team=team, key=new)
    here = {"networks": ["192.0.2.0/24"]}
    of_chat = f"PUT {TEAM}/applications/{{application}}/networks"
    story.do(asha, of_chat, here, "application.networks_changed", team=team, application=chat)
    own = story.do(asha, f"POST {TEAM}/own-keys", {"name": "My laptop"}, "key.created", team=team)["id"]
    story.do(asha, f"DELETE {TEAM}/own-keys/{{key}}", None, "key.revoked", team=team, key=own)
    story.do(asha, f"POST {TEAM}/report-keys", {"name": "My assistant"}, "key.created", team=team)
    # One pass for each question in the playground. The question itself has a trace that names the person.
    story.do(asha, f"POST {TEAM}/passes", None, team=team)


def limits_and_routes(story: Story, asha: Person, team: str, model: str) -> None:
    day = {"team": team, "period": "day"}  # the month has a cap by now, and such a budget cannot be removed
    limit = {"limit_micro_inr": 5 * RUPEE, "limit_tokens": None}
    story.do(asha, f"PUT {TEAM}/budgets/{{period}}", limit, "budget.changed", **day)
    story.do(asha, f"DELETE {TEAM}/budgets/{{period}}", None, "budget.removed", **day)
    form = {"pii_mode": "block", "blocked_topics": ["weather"], "schema_repair": True}
    story.do(asha, f"PUT {TEAM}/guardrails", form, "guardrail.changed", team=team)

    wish: dict[str, Any] = {"name": "Each person", "for_each": "person", "period": "day", "limit_requests": 5}
    new = {"team": team, "limit": story.do(asha, f"POST {TEAM}/limits", wish, "budget.limit_created", team=team)["id"]}
    story.do(asha, f"PUT {TEAM}/limits/{{limit}}", wish | {"limit_requests": 6}, "budget.limit_changed", **new)
    story.do(asha, f"DELETE {TEAM}/limits/{{limit}}", None, "budget.limit_removed", **new)
    room = {"name": "On call", "kind": "slack", "address": "https://models.example/room"}
    new["room"] = story.do(asha, f"POST {TEAM}/alert-channels", room, "budget.channel_added", team=team)["id"]
    story.do(asha, f"POST {TEAM}/alert-channels/{{room}}/test", None, "budget.channel_tested", **new)
    story.do(asha, f"DELETE {TEAM}/alert-channels/{{room}}", None, "budget.channel_removed", **new)

    checks: dict[str, Any] = {"name": "no-secrets", "checks": [{"kind": "secrets"}]}
    group = story.do(asha, f"POST {TEAM}/guardrail-groups", checks, "guardrail.group_created", team=team)["id"]
    wish = {"name": "No secrets", "group_id": group, "places": ["question"]}
    policy = story.do(asha, f"POST {TEAM}/policies", wish, "guardrail.policy_created", team=team)["id"]
    place = {"team": team, "group_id": group, "policy_id": policy}
    story.do(asha, f"PUT {TEAM}/policies/{{policy_id}}", wish | {"is_on": False}, "guardrail.policy_changed", **place)
    story.do(asha, f"DELETE {TEAM}/policies/{{policy_id}}", None, "guardrail.policy_removed", **place)
    story.do(asha, f"PUT {TEAM}/guardrail-groups/{{group_id}}", checks, "guardrail.group_changed", **place)
    story.do(asha, f"DELETE {TEAM}/guardrail-groups/{{group_id}}", None, "guardrail.group_removed", **place)

    wish = {"name": "chat", "strategy": "cheapest", "targets": [{"model_id": model}]}
    route = story.do(asha, f"POST {TEAM}/routes", wish, "route.created", team=team)["id"]
    place = {"team": team, "route": route}
    story.do(asha, f"PUT {TEAM}/routes/{{route}}", wish | {"strategy": "fastest"}, "route.changed", **place)
    story.do(asha, f"PUT {TEAM}/default-route", {"route_id": route}, "route.default_chosen", team=team)
    story.console.ask(asha, "PUT", f"/api/teams/{team}/default-route", {"route_id": None})
    story.do(asha, f"DELETE {TEAM}/routes/{{route}}", None, "route.removed", **place)


def who_may_use_it(story: Story, asha: Person, team: str, model: str) -> None:
    """The team keeps a model for its managers, and then somebody else asks for it."""
    ravi = story.console.add_person("ravi", uuid.UUID(team), "Developer")
    place = {"team": team, "thing": model}
    address = f"{TEAM}/things/{{thing}}/access"
    story.do(asha, f"PUT {address}", {"is_kept": True, "is_listed": False}, "access.changed", **place)
    manager = str(story.console.find_role(uuid.UUID(team), "Manager"))
    form = {"to_kind": "role", "to_id": manager}
    grant = story.do(asha, f"POST {address}", form, "access.given", **place)["id"]
    story.do(asha, f"DELETE {address}/{{grant}}", None, "access.taken_back", **place, grant=grant)

    ask = f"POST {TEAM}/change-requests/access"
    wish = {"thing_id": model, "days": 30, "note": "For the new menu"}
    request = story.do(ravi, ask, wish, "request.created", team=team)["id"]
    decide = f"PUT {TEAM}/change-requests/access/{{id}}"
    story.do(asha, decide, {"is_approved": True}, "access.given", "request.approved", team=team, id=request)


def a_bigger_cap(story: Story, asha: Person, team: str) -> None:
    ask = f"POST {TEAM}/change-requests/bigger-caps"
    wish = {"period": "month", "cap_micro_inr": 20 * RUPEE, "note": "Diwali"}
    first = story.do(asha, ask, wish, "request.created", team=team)["id"]
    story.do(asha, f"DELETE {TEAM}/change-requests/{{id}}", None, "request.withdrawn", team=team, id=first)
    second = story.do(asha, ask, wish, "request.created", team=team)["id"]
    decide = "PUT /api/platform/change-requests/bigger-caps/{id}"
    story.do(story.approver, decide, {"is_approved": True}, "budget.cap_set", "request.approved", id=second)


def a_model_of_our_own(story: Story) -> str:
    """Return a model that every team can use."""
    boss, maker, own = story.boss, story.maker, f"{TEAM}/provider-accounts"
    ids: dict[str, Any] = {"team": PLATFORM}
    place, secrets = {"base_url": "https://models.example/v1"}, {"credential": "sk-invented"}
    form = {**place, **secrets, "name": f"own-{uuid.uuid4().hex[:8]}", "vendor": "openai"}
    ids["id"] = story.do(maker, f"POST {own}", form, "provider.prepared", **ids)["id"]
    story.do(maker, f"PUT {own}/{{id}}", place, "provider.changed", **ids)
    names = {"names": ["gpt-6-luna", "gpt-6.2-sol"]}
    story.do(maker, f"POST {own}/{{id}}/known-models", names, "model.prepared", "model.prepared", **ids)
    model = {
        **{"upstream_name": "llama", "context_window": 8192},
        **{"input_micro_inr_per_mtok": 5 * RUPEE, "output_micro_inr_per_mtok": 7 * RUPEE},
    }
    named = {"name": "llama", **model}
    ids["model"] = story.do(maker, f"POST {own}/{{id}}/models", named, "model.prepared", **ids)["id"]
    story.do(maker, f"PUT {own}/{{id}}/models/{{model}}", model, "model.changed", **ids)

    ask, note = f"POST {own}/{{id}}/approval", {"note": "Cheaper"}
    first = story.do(maker, ask, note, "request.created", **ids)["id"]
    story.do(maker, f"DELETE {TEAM}/change-requests/{{id}}", None, "request.withdrawn", team=PLATFORM, id=first)
    second = story.do(maker, ask, note, "request.created", **ids)["id"]
    decide = "PUT /api/platform/change-requests/endpoints/{id}"
    story.do(story.approver, decide, {"is_approved": True}, "request.approved", id=second)

    story.do(boss, f"PUT {own}/{{id}}/secrets", secrets, "provider.credential_replaced", **ids)
    for enabled in (False, True):
        story.do(boss, f"PUT {own}/{{id}}/switch", {"enabled": enabled}, "provider.changed", **ids)
    judged = {"enabled": True, "quality": 0.7}
    story.do(boss, f"PUT {own}/{{id}}/models/{{model}}/switch", judged, "model.changed", **ids)
    price = {"input_micro_inr_per_mtok": 1, "output_micro_inr_per_mtok": 2, "source_url": "https://models.example"}
    story.do(boss, "POST /api/platform/models/{model}/prices", price, "price.added", **ids)
    there = "/api/platform/teams/{team}/provider-accounts/{id}"
    story.do(boss, f"PUT {there}/data-level", {"data_level": "confidential"}, "provider.changed", **ids)
    story.do(boss, f"DELETE {there}/approval", None, "provider.approval_taken_back", **ids)
    third = story.do(maker, ask, note, "request.created", **ids)["id"]
    story.do(story.approver, decide, {"is_approved": True}, "request.approved", id=third)
    return str(ids["model"])


def a_tool_server(story: Story, asha: Person, team: str) -> None:
    console, own, ids = story.console, f"{TEAM}/tool-servers", {"team": team}
    place = {"url": "https://models.example/mcp"}
    form = {**place, "name": f"own-{uuid.uuid4().hex[:8]}", "description": "Orders", "credential": "invented"}
    ids["id"] = story.do(asha, f"POST {own}", form, "tool.server_added", **ids)["id"]
    story.do(asha, f"PUT {own}/{{id}}", place, "tool.server_changed", **ids)
    console.tool_gateway.say({"name": "find_order"})
    story.do(asha, f"POST {own}/{{id}}/look", None, "tool.server_looked_at", **ids)
    servers = console.ask(asha, "GET", f"/api/teams/{team}/tool-servers")[1]
    ids["tool"] = next(one for one in servers if one["id"] == ids["id"])["tools"][0]["id"]
    marks = {"enabled": True, "effect": "read", "needs_approval": False, "own_description": "Finds an order"}
    story.do(asha, f"PUT {own}/{{id}}/tools/{{tool}}", marks, "tool.changed", **ids)
    request = story.do(asha, f"POST {own}/{{id}}/approval", {"note": "For refunds"}, "request.created", **ids)["id"]
    decide = "PUT /api/platform/change-requests/tools/{id}"
    story.do(story.approver, decide, {"is_approved": True}, "request.approved", id=request)
    story.do(asha, f"PUT {own}/{{id}}/secrets", {"credential": "new"}, "tool.credential_replaced", **ids)
    story.do(asha, f"PUT {own}/{{id}}/switch", {"enabled": True}, "tool.server_changed", **ids)
    story.do(asha, f"PUT {own}/{{id}}/result-level", {"result_level": "confidential"}, "tool.server_changed", **ids)

    chosen = {"description": "For the chat", "tools": [{"tool_id": ids["tool"], "name": "orders"}]}
    named, virtual = {"name": f"v-{uuid.uuid4().hex[:8]}"}, f"{TEAM}/virtual-servers"
    made = story.do(asha, f"POST {virtual}", {**named, **chosen}, "tool.server_added", team=team)["id"]
    story.do(asha, f"PUT {virtual}/{{id}}", chosen, "tool.server_changed", team=team, id=made)

    document = '{"openapi": "3.1.0", "paths": {"/orders": {"get": {}}}}'
    service = {**form, "name": f"o-{uuid.uuid4().hex[:8]}", "document": document}
    web = story.do(asha, f"POST {own}", service, "tool.server_added", "tool.server_looked_at", team=team)["id"]
    other = {"document": document.replace("get", "post")}
    story.do(asha, f"PUT {own}/{{id}}/document", other, "tool.server_looked_at", team=team, id=web)

    personal = {"url": "https://models.example/mcp", "sign_in": "person", "name": f"p-{uuid.uuid4().hex[:8]}"}
    mails = story.do(asha, f"POST {own}", personal, "tool.server_added", team=team)["id"]
    # To begin changes nothing yet: whoever does not come back has not signed in.
    where = story.do(asha, f"POST {own}/{{id}}/sign-in", None, team=team, id=mails)["address"]
    back = {"state": where.partition("state=")[2], "code": "asha"}
    story.do(asha, f"POST {TEAM}/tool-sign-ins", back, "tool.signed_in", team=team)
    story.do(asha, f"DELETE {own}/{{id}}/sign-in", None, "tool.signed_out", team=team, id=mails)

    there = "/api/platform/teams/{team}/tool-servers/{id}"
    story.do(story.approver, f"PUT {there}/data-level", {"data_level": "public"}, "tool.server_changed", **ids)
    story.do(story.approver, f"DELETE {there}/approval", None, "tool.approval_taken_back", **ids)
    story.do(asha, f"DELETE {own}/{{id}}", None, "tool.server_removed", **ids)


def approval_of_calls(story: Story, asha: Person, team: str) -> None:
    wish: dict[str, Any] = {"name": "Refunds", "arguments": [{"name": "amount", "is": "over", "value": "500"}]}
    new = {"team": team, "rule": story.do(asha, f"POST {TEAM}/tool-rules", wish, "tool.rule_created", team=team)["id"]}
    story.do(asha, f"PUT {TEAM}/tool-rules/{{rule}}", wish | {"outcome": "refuse"}, "tool.rule_changed", **new)
    story.do(asha, f"DELETE {TEAM}/tool-rules/{{rule}}", None, "tool.rule_removed", **new)
    decide = f"PUT {TEAM}/tool-calls/{{call}}"
    first, second = (ask_gateway(story.console, uuid.UUID(team), number=number)["id"] for number in range(2))
    story.do(asha, decide, {"is_approved": True}, "tool.call_approved", team=team, call=first)
    story.do(asha, decide, {"is_approved": False, "reason": "Too much"}, "tool.call_refused", team=team, call=second)


def knowledge(story: Story, database: Database, asha: Person, team: str) -> None:
    here = f"{TEAM}/knowledge"
    wish: dict[str, Any] = {"description": "Rules", "data_level": "public"}
    name = {"name": f"kb-{uuid.uuid4().hex[:8]}"}
    ids = {"team": team, "base": story.do(asha, f"POST {here}", name | wish, "knowledge.base_added", team=team)["id"]}
    story.do(asha, f"PUT {here}/{{base}}", wish | {"enabled": False}, "knowledge.base_changed", **ids)
    documents = f"{here}/{{base}}/documents"
    file = {"file_name": "rules.txt", "content": "UnVsZXM="}
    actions = ("knowledge.document_added", "knowledge.version_added")
    ids["document"] = story.do(asha, f"POST {documents}", {"name": "Rules", **file}, *actions, **ids)["id"]
    form = {"enabled": True, "responsible_id": None}
    story.do(asha, f"PUT {documents}/{{document}}", form, "knowledge.document_changed", **ids)
    question = {"question": "Which rules?", "document_id": ids["document"]}
    saved = story.do(asha, f"POST {here}/{{base}}/questions", question, "knowledge.question_added", **ids)["id"]
    story.do(asha, f"DELETE {here}/{{base}}/questions/{{id}}", None, "knowledge.question_removed", id=saved, **ids)

    versions = f"{documents}/{{document}}/versions"
    second = story.do(asha, f"POST {versions}", file | {"content": "TmV3"}, "knowledge.version_added", **ids)["id"]
    refused = {"is_approved": False, "reason": "Too short"}
    story.do(asha, f"PUT {versions}/{{id}}", refused, "knowledge.version_refused", id=second, **ids)
    third = story.do(asha, f"POST {versions}", file | {"content": "TmV3ZXI="}, "knowledge.version_added", **ids)["id"]
    with database.transaction("postgres") as owner:  # as if it had been read, and uploaded by somebody else
        owner.execute(
            "UPDATE knowledge.versions SET state = 'ready', uploaded_by = %s WHERE id = %s", [story.boss.id, third]
        )
    story.do(asha, f"PUT {versions}/{{id}}", {"is_approved": True}, "knowledge.version_approved", id=third, **ids)
    story.do(asha, f"DELETE {documents}/{{document}}", None, "knowledge.document_removed", **ids)
    story.do(asha, f"DELETE {here}/{{base}}", None, "knowledge.base_removed", **ids)


def agents(story: Story, database: Database, asha: Person, team: str) -> None:
    skill: dict[str, Any] = {"description": "How we say sorry", "content": "Once."}
    name = {"name": f"s-{uuid.uuid4().hex[:8]}"}
    here = f"{TEAM}/skills"
    made = story.do(asha, f"POST {here}", name | skill, "skill.added", team=team)["id"]
    story.do(asha, f"PUT {here}/{{id}}", skill | {"content": "Twice."}, "skill.changed", team=team, id=made)
    story.do(asha, f"DELETE {here}/{{id}}", None, "skill.removed", team=team, id=made)

    here = f"{TEAM}/agents"
    form: dict[str, Any] = {"title": "Helper", "role_id": str(story.console.find_role(uuid.UUID(team), "Viewer"))}
    name = {"name": f"a-{uuid.uuid4().hex[:8]}"}
    actions = ("application.created", "agent.created")
    ids = {"team": team, "agent": story.do(asha, f"POST {here}", name | form, *actions, team=team)["id"]}
    one = f"{here}/{{agent}}"
    story.do(asha, f"PUT {one}", form | {"title": "Best helper"}, "agent.changed", **ids)
    version = {"instructions": "Help.", "model": "auto", "remembers": True}
    version = story.do(asha, f"POST {one}/versions", version, "agent.version_added", **ids)["id"]
    story.do(asha, f"PUT {one}/live", {"version_id": version}, "agent.released", **ids)
    line: dict[str, Any] = {"name": "Morning", "question": "News?", "days": [1], "at_time": "08:00"}
    made = story.do(asha, f"POST {one}/schedules", line, "agent.schedule_added", **ids)["id"]
    changed = line | {"days": [2]}
    story.do(asha, f"PUT {one}/schedules/{{id}}", changed, "agent.schedule_changed", id=made, **ids)
    story.do(asha, f"DELETE {one}/schedules/{{id}}", None, "agent.schedule_removed", id=made, **ids)

    # What people ask is in the runs of the agent, and what it notes about them is their own affair.
    session = story.do(asha, f"POST {one}/sessions", {"question": "Hello"}, **ids)["id"]
    stop = f"POST {one}/sessions/{{session}}/runs/{{run}}/stop"
    with database.transaction("postgres") as owner:
        row = owner.execute("SELECT id FROM agents.runs WHERE session_id = %s", [session]).fetchone()
        note = owner.execute(
            "INSERT INTO agents.memories (agent_id, person_id, text) VALUES (%s, %s, 'No onions') RETURNING id",
            [ids["agent"], asha.id],
        ).fetchone()
    assert row is not None and note is not None
    story.do(asha, stop, None, session=session, run=row[0], **ids)
    story.do(asha, f"POST {one}/sessions/{{session}}/questions", {"question": "And?"}, session=session, **ids)
    story.do(asha, f"DELETE {one}/memories/{{note}}", None, note=note[0], **ids)


def saved_prompts(story: Story, database: Database, asha: Person, team: str) -> None:
    here = f"{TEAM}/prompts"
    ids = {"team": team}
    name = {"name": f"p-{uuid.uuid4().hex[:8]}"}
    ids["prompt"] = story.do(asha, f"POST {here}", name, "prompt.created", **ids)["id"]
    one = f"{here}/{{prompt}}"
    story.do(asha, f"PUT {one}", {"description": "Says sorry"}, "prompt.changed", **ids)
    text = {"messages": [{"role": "system", "content": "Say sorry."}]}
    version = {"version_id": story.do(asha, f"POST {one}/versions", text, "prompt.version_added", **ids)["id"]}
    story.do(asha, f"PUT {one}/labels/{{label}}", version, "prompt.label_moved", label="staging", **ids)
    story.do(asha, f"DELETE {one}/labels/{{label}}", None, "prompt.label_removed", label="staging", **ids)
    wish = version | {"note": "Better"}
    ids["request"] = story.do(asha, f"POST {one}/releases", wish, "request.created", **ids)["request_id"]
    with database.transaction("postgres") as owner:  # as if somebody else had asked
        owner.execute(
            "UPDATE control.change_requests SET requested_by = %s WHERE id = %s", [story.boss.id, ids["request"]]
        )
    actions = ("prompt.released", "request.approved")
    story.do(asha, f"PUT {TEAM}/change-requests/releases/{{request}}", {"is_approved": True}, *actions, **ids)
    story.do(asha, f"PUT {TEAM}/release-rule", {"needs_approval": False}, "team.release_rule_changed", team=team)
    story.do(asha, f"DELETE {one}", None, "prompt.removed", **ids)


def evaluations(story: Story, database: Database, asha: Person, team: str) -> None:
    ids = {"team": team}
    sets, runs = f"{TEAM}/datasets", f"{TEAM}/evaluations"
    ids["set"] = story.do(asha, f"POST {sets}", {"name": "Refunds"}, "dataset.created", **ids)["id"]
    one = f"{sets}/{{set}}"
    story.do(asha, f"PUT {one}", {"name": "Refunds 2"}, "dataset.changed", **ids)
    story.do(asha, f"POST {one}/items", {"items": [{"expected": "Yes"}]}, "dataset.items_added", **ids)
    with database.transaction("postgres") as owner:
        prompt, version = uuid.uuid4(), uuid.uuid4()
        owner.execute(
            "INSERT INTO control.prompts (id, team_id, name) VALUES (%s, %s, %s)", [prompt, team, f"p-{prompt.hex[:8]}"]
        )
        owner.execute(
            """INSERT INTO control.prompt_versions (id, prompt_id, team_id, number, messages, variables, created_by)
            VALUES (%s, %s, %s, 1, '[{"role": "system", "content": "Hi"}]', '[]', %s)""",
            [version, prompt, team, asha.id],
        )
    wish = {"dataset_id": ids["set"], "version_ids": [str(version)], "models": ["auto"]}
    ids["run"] = story.do(asha, f"POST {runs}", wish, "evaluation.started", **ids)["id"]
    story.do(asha, f"POST {runs}/{{run}}/stop", None, "evaluation.stopped", **ids)
    with database.transaction("postgres") as owner:
        row = owner.execute("SELECT id FROM control.dataset_items WHERE dataset_id = %s", [ids["set"]]).fetchone()
    assert row is not None
    story.do(asha, f"DELETE {one}/items/{{item}}", None, "dataset.item_removed", item=str(row[0]), **ids)
    story.do(asha, f"DELETE {one}", None, "dataset.removed", **ids)


def refunds(story: Story, database: Database, asha: Person, team: str) -> None:
    rules = {f"most_for_{whom}_micro_inr": 10**9 for whom in ("an_order", "a_customer", "an_agent")}
    allow = "PUT /api/platform/teams/{team}/refund-rules"
    changed = "team.refund_rules_changed"
    story.do(story.boss, allow, rules | {"ceiling_micro_inr": 10**9, "days": 2}, changed, team=team)
    for is_approved in (True, False):
        with database.transaction("postgres") as owner:
            row = owner.execute(ADD_WAITING_REFUND, [team]).fetchone()
        assert row is not None
        action = "refund.approved" if is_approved else "refund.refused"
        form = {"is_approved": is_approved, "note": "We looked at it"}
        story.do(asha, f"PUT {TEAM}/refunds/{{refund}}", form, action, team=team, refund=row[0])
    story.do(story.boss, "DELETE /api/platform/teams/{team}/refund-rules", None, changed, team=team)


def for_all_teams(story: Story, model: str) -> None:
    boss, maker = story.boss, story.maker
    role = {"name": f"Night {uuid.uuid4().hex[:8]}", "permissions": ["usage.read"]}
    made = story.do(boss, "POST /api/platform/roles", role, "role.created")["id"]
    story.do(boss, "PUT /api/platform/roles/{id}", role | {"permissions": []}, "role.changed", id=made)
    story.do(boss, "DELETE /api/platform/roles/{id}", None, "role.removed", id=made)
    rules = {"application_days": None, "own_days": 90, "needs_owner": False}
    story.do(boss, "PUT /api/platform/key-rules", rules | {"own_days": 89}, "key.rules_changed")
    story.do(boss, "PUT /api/platform/key-rules", rules, "key.rules_changed")
    route: dict[str, Any] = {"name": f"r-{uuid.uuid4().hex[:8]}", "strategy": "cheapest"}
    route["targets"] = [{"model_id": model}]
    made = story.do(maker, "POST /api/platform/routes", route, "route.created")["id"]
    story.do(maker, "PUT /api/platform/routes/{id}", route | {"strategy": "fastest"}, "route.changed", id=made)
    story.do(maker, "DELETE /api/platform/routes/{id}", None, "route.removed", id=made)


def a_false_alarm(story: Story, asha: Person, team: str, telemetry: Database) -> None:
    policy = str(uuid.uuid4())
    finding = {"kind": "secrets", "count": 1, "policy_id": policy, "policy": "x", "place": "answer", "action": "noted"}
    sent = trace(team, guardrail_actions=[finding])
    add_traces(telemetry, sent)
    address = f"{TEAM}/requests/{{request}}/false-alarms/{{policy}}"
    ids = {"team": team, "request": sent["request_id"], "policy": policy}
    story.do(asha, f"PUT {address}", None, "guardrail.false_alarm_marked", **ids)
    story.do(asha, f"DELETE {address}", None, "guardrail.false_alarm_unmarked", **ids)
    address = f"{TEAM}/requests/{{request}}/opinion"
    ids = {"team": team, "request": sent["request_id"]}
    story.do(asha, f"PUT {address}", {"is_good": False, "reason": "wrong"}, "message.judged", **ids)
    story.do(asha, f"DELETE {address}", None, "message.judgement_removed", **ids)


def test_every_change_leaves_its_line(console: ConsoleForTests, telemetry: Database) -> None:
    story = Story(console)
    asha = accounts(story)
    team = a_team(story, asha)
    people_and_roles(story, asha, team)
    keys(story, asha, team)
    a_bigger_cap(story, asha, team)
    model = a_model_of_our_own(story)
    limits_and_routes(story, asha, team, model)
    who_may_use_it(story, asha, team, model)
    a_tool_server(story, asha, team)
    approval_of_calls(story, asha, team)
    knowledge(story, console.database, asha, team)
    agents(story, console.database, asha, team)
    saved_prompts(story, console.database, asha, team)
    evaluations(story, console.database, asha, team)
    refunds(story, console.database, asha, team)
    for_all_teams(story, model)
    a_false_alarm(story, asha, team, telemetry)

    app = console.client.app
    assert isinstance(app, FastAPI)
    changing = {f"{one.method} {one.path}" for one in list_addresses(app) if one.method != "GET"}
    assert len(changing) == len(story.used)
    assert {without_names(address) for address in changing} == {without_names(address) for address in story.used}


def without_names(address: str) -> str:
    """The names in brackets are shorter here than in the API: "{team}" and "{team_id}"."""
    return "/".join("{}" if part.startswith("{") else part for part in address.split("/"))
