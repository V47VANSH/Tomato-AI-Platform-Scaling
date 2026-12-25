"""Prepare everything the support chat needs:  python -m control_plane.operate prepare-support

A real team would do this in the console, and this command does the same, through the same code. Two invented people
work together, because whoever writes a document may not approve it. Nobody can sign in as them. It can run again at
any time, and changes only what is not as it should be.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.resources import files

from sqlalchemy import text

from control_plane.database.connection import Database
from control_plane.domain.access import Access
from control_plane.domain.keys import START, NewKey, hash_key
from control_plane.domain.people import Session, SignedIn
from control_plane.domain.permissions import Permission
from control_plane.domain.refunds import RefundRules
from control_plane.repositories import agents as agent_rows
from control_plane.repositories import applications as application_rows
from control_plane.repositories import key_rules, people, roles
from control_plane.repositories import knowledge as knowledge_rows
from control_plane.repositories import refunds as refund_rows
from control_plane.repositories import teams as team_rows
from control_plane.repositories.agents import NewAgentVersion
from control_plane.repositories.knowledge import NewVersion
from control_plane.services import agents, applications, keys, knowledge, platform_teams, policies, refunds
from control_plane.services.access import look_as
from control_plane.services.agents import AgentWish
from control_plane.services.keys import KeyWish
from control_plane.services.knowledge import BaseWish
from control_plane.services.members import add_member
from control_plane.services.visit import Visit

RUPEE = 1_000_000
RULES = RefundRules(  # the document refund-policy.md says the same to the customers
    most_for_an_order_micro_inr=500 * RUPEE,
    most_for_a_customer_micro_inr=1_000 * RUPEE,
    most_for_an_agent_micro_inr=20_000 * RUPEE,
    ceiling_micro_inr=5_000 * RUPEE,
    days=2,
)
DAY_BUDGET = 200 * RUPEE  # anybody can open the chat, so it can never cost more than this
AGENT = "refund-helper"
BASE = "refund-policy"
DOCUMENT = "Refund policy"
CHAT = "support-chat"  # the application
NOT_READ_YET = "The refund policy was not read yet. Is the agent runtime running? Then please run this command again."


@dataclass(frozen=True)
class Demo:
    team: str  # its short name
    model: str  # or a route
    key: str  # what the chat proves itself with
    admin_email: str  # who gets the team into their console, too. Empty: nobody
    patience: float = 120  # seconds, until the agent runtime has read the document


@dataclass(frozen=True)
class Worker:
    email: str
    name: str
    role: str


BUILDER = Worker("support.builder@demo.example", "Demo Builder", "Developer")
APPROVER = Worker("support.approver@demo.example", "Demo Approver", "Admin")


async def prepare(database: Database, demo: Demo) -> str:
    """Return what was done, in words. A LookupError says why it could not be done."""
    if not demo.key.startswith(START) or len(demo.key) < len(START) + 32:
        raise LookupError(f"TOMATO_SUPPORT_KEY has to begin with {START}, with at least 32 random characters after it")
    has_key = await check_key(database, demo)  # first, so that a wrong one leaves nothing behind
    team_id = await prepare_team(database, demo)
    base_id = await prepare_document(database, team_id)
    await approve_document(database, team_id, base_id, demo.patience)
    agent = await prepare_agent(database, team_id, base_id, demo.model)
    if not has_key:
        await prepare_key(database, team_id, demo.key)
    return f"The support chat is ready. The team is {demo.team}, and its agent is {agent}."


async def prepare_team(database: Database, demo: Demo) -> uuid.UUID:
    async with database.platform.begin() as connection:
        await people.wait_for_turn(connection, "support chat")
        ids = {}
        for worker in (BUILDER, APPROVER):
            found = await people.find_account(connection, worker.email)
            ids[worker] = found or uuid.uuid4()
            if found is None:
                await people.add_account(connection, ids[worker], worker.email, worker.name, must_change_password=False)
        await people.set_identity(connection, people.PLATFORM_TEAM, ids[APPROVER])
        access = Access(people.PLATFORM_TEAM, frozenset(Permission))
        visit = Visit(connection, sign_in(ids[APPROVER], APPROVER), access, log=None, traces=database.all_traces)
        team_id = await team_rows.find_team(connection, demo.team)
        if team_id is None:
            team_id = await platform_teams.add_team(visit, demo.team, "Customer Support")
            await platform_teams.assign_admin(visit, team_id, ids[APPROVER])
        if await refund_rows.read_rules(connection, team_id) is None:
            await refunds.set_rules(visit, team_id, RULES)
        admin = await people.find_account(connection, demo.admin_email.lower()) if demo.admin_email else None
        if admin and (await people.read_standing(connection, admin, team_id) or NOBODY).permissions is None:
            await platform_teams.assign_admin(visit, team_id, admin)
        is_builder_here = (await people.read_standing(connection, ids[BUILDER], team_id) or NOBODY).permissions
    if is_builder_here is None:
        async with visit_as(database, team_id, APPROVER) as visit:
            await add_member(visit, BUILDER.email, await roles.find_shared_role(visit.connection, BUILDER.role))
            await policies.set_budget(visit, "day", DAY_BUDGET, None)
    return team_id


async def prepare_document(database: Database, team_id: uuid.UUID) -> uuid.UUID:
    async with visit_as(database, team_id, BUILDER) as visit:
        bases = await knowledge_rows.list_bases(visit.connection, look_as(visit))
        base_id = next((base.id for base in bases if base.is_ours and base.name.endswith(BASE)), None)
        if base_id is None:
            wish = BaseWish("When customers get money back, how long it takes, and what is not refunded", "public")
            base_id = await knowledge.add_base(visit, BASE, wish)
        content = read_file("refund-policy.md").encode()
        version = NewVersion("refund-policy.md", "markdown", content, valid_from=None, valid_until=None)
        documents = await knowledge_rows.list_documents(visit.connection, base_id)
        known = next((document.id for document in documents if document.name == DOCUMENT), None)
        if known is None:
            await knowledge.add_document(visit, base_id, DOCUMENT, None, version)
        elif not await knowledge_rows.is_the_same(visit.connection, known, content):
            await knowledge.add_version(visit, base_id, known, version)
        return base_id


async def approve_document(database: Database, team_id: uuid.UUID, base_id: uuid.UUID, patience: float) -> None:
    """The agent runtime reads a new document within seconds."""
    give_up_at = time.monotonic() + patience
    while True:
        async with visit_as(database, team_id, APPROVER) as visit:
            documents = await knowledge_rows.list_documents(visit.connection, base_id)
            document_id = next(document.id for document in documents if document.name == DOCUMENT)
            newest = (await knowledge_rows.list_versions(visit.connection, team_id, document_id, visit.person.id))[0]
            if newest.decision != "waiting":
                return
            if newest.state == "ready":
                await knowledge.decide(visit, base_id, document_id, newest.id, is_approved=True, reason="")
                return
        if time.monotonic() >= give_up_at:
            raise LookupError(NOT_READ_YET)
        await asyncio.sleep(1)


async def prepare_agent(database: Database, team_id: uuid.UUID, base_id: uuid.UUID, model: str) -> str:
    """Return its name."""
    wish = NewAgentVersion(
        instructions=read_file("instructions.md").strip(),
        model=model,
        things=[base_id],
        remembers=False,
        serves_customers=True,
        most_steps=10,
        most_seconds=90,
        most_tokens=60_000,
        note="Prepared by a command",
    )
    async with visit_as(database, team_id, BUILDER) as visit:
        agent = await find_agent(visit)
        if agent is None:
            role = await roles.find_shared_role(visit.connection, "Viewer")
            about = AgentWish("Refund helper", "Answers Tomato's customers in the support chat", None, role)
            await agents.add_agent(visit, AGENT, about, runs_elsewhere=False)
            agent = await find_agent(visit)
            assert agent is not None  # noqa: S101  we have just made it
        versions = await agent_rows.list_versions(visit.connection, team_id, agent.id)
        fitting = next((version for version in versions if is_same(version, wish)), None)
        version_id = fitting.id if fitting else await agents.add_version(visit, agent.id, wish)
    async with visit_as(database, team_id, APPROVER) as visit:
        _, live = await agent_rows.read_role(visit.connection, team_id, agent.id)
        if live != version_id:
            await agents.make_live(visit, agent.id, version_id)
    return agent.name


async def find_agent(visit: Visit) -> agent_rows.Agent | None:
    found = await agent_rows.list_agents(visit.connection, look_as(visit))
    return next((agent for agent in found if agent.is_ours and agent.name.endswith(AGENT)), None)


def is_same(version: agent_rows.AgentVersion, wish: NewAgentVersion) -> bool:
    return (version.instructions, version.model, list(version.things), version.serves_customers) == (
        wish.instructions,
        wish.model,
        list(wish.things),
        wish.serves_customers,
    )


async def check_key(database: Database, demo: Demo) -> bool:
    """Whether it works already."""
    async with database.platform.begin() as connection:
        row = (await connection.execute(text(FIND_KEY), {"key_hash": hash_key(demo.key)})).one_or_none()
    if row is None:
        return False
    if row.team != demo.team:
        raise LookupError("TOMATO_SUPPORT_KEY is a key of another team. Please choose a new one.")
    if not row.works:
        raise LookupError("The key in TOMATO_SUPPORT_KEY has ended. Please choose a new one.")
    return True


async def prepare_key(database: Database, team_id: uuid.UUID, secret: str) -> None:
    """The chat has its key in its settings already, and here it begins to work."""
    async with visit_as(database, team_id, APPROVER) as visit:
        application = await application_rows.find_by_name(visit.connection, team_id, CHAT)
        if application is None:
            about = "The chat in which customers of Tomato get help"
            await applications.create_application(visit, CHAT, about, visit.person.id)
            application = await application_rows.find_by_name(visit.connection, team_id, CHAT)
            assert application is not None  # noqa: S101  we have just made it
        days = (await key_rules.read_rules(visit.connection)).application_days
        wish = KeyWish(
            application=application.name,
            application_id=application.id,
            environment="production",
            role_id=await roles.find_shared_role(visit.connection, "Viewer"),
            uses=("customer_passes",),
            expires_at=None if days is None else datetime.now(UTC) + timedelta(days=days),
        )
        key = NewKey(secret, secret[: len(START) + 4], hash_key(secret))
        await keys.create_key(visit.connection, visit.actor, team_id, wish, key)


FIND_KEY = """
SELECT teams.slug AS team, keys.revoked_at IS NULL AND (keys.expires_at IS NULL OR keys.expires_at > now()) AS works
FROM control.api_keys AS keys JOIN control.teams ON teams.id = keys.team_id WHERE keys.key_hash = :key_hash
"""
NOBODY = people.Standing(is_over=False, is_disabled=False, must_change_password=False, role_id=None, permissions=None)


@asynccontextmanager
async def visit_as(database: Database, team_id: uuid.UUID, worker: Worker) -> AsyncIterator[Visit]:
    """One transaction, with the rights that this person has in the team, and with the row rules of the database."""
    async with database.platform.begin() as connection:
        person_id = await people.find_account(connection, worker.email)
    assert person_id is not None  # noqa: S101  prepare_team has made it
    async with database.team.begin() as connection:
        await people.set_identity(connection, team_id, person_id)
        standing = await people.read_standing(connection, person_id, team_id)
        if standing is None or standing.permissions is None or standing.is_disabled:
            raise LookupError(f"{worker.name} is not in the team any more. Please add {worker.email} as {worker.role}.")
        access = Access(team_id, frozenset(standing.permissions), standing.role_id)
        yield Visit(connection, sign_in(person_id, worker), access, log=team_id, traces=database.team_traces)


def sign_in(person_id: uuid.UUID, worker: Worker) -> SignedIn:
    now = datetime.now(UTC)
    return SignedIn(person_id, worker.email, Session(uuid.uuid4(), now, now))


def read_file(name: str) -> str:
    return files("control_plane.support_chat").joinpath(name).read_text(encoding="utf-8")
