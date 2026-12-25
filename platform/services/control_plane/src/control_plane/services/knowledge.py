"""Knowledge of the company: who may add documents, and that a second person approves each new version."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from control_plane.domain.knowledge import LARGEST_FILE, compare
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotFound
from control_plane.domain.provider_accounts import DataLevel, name_in_company
from control_plane.repositories import knowledge as rows
from control_plane.repositories import teams as team_rows
from control_plane.repositories import tool_servers
from control_plane.repositories.knowledge import DocumentVersion, KnowledgeBase, KnowledgeDocument, NewVersion
from control_plane.services.access import look_as
from control_plane.services.visit import Visit


@dataclass(frozen=True)
class BaseWish:
    description: str
    data_level: DataLevel
    enabled: bool = True
    documents: Sequence[UUID] | None = None  # None: it is no combined one


async def find_base(visit: Visit, base_id: UUID, *, is_ours: bool = True) -> KnowledgeBase:
    for base in await rows.list_bases(visit.connection, look_as(visit)):
        if base.id == base_id and (base.is_ours or not is_ours):
            return base
    raise NotFound("There is no such knowledge base here.")


async def find_document(visit: Visit, base_id: UUID, document_id: UUID) -> KnowledgeDocument:
    """A document that is in a base of this team itself, and not only chosen there."""
    await find_base(visit, base_id)
    for document in await rows.list_documents(visit.connection, base_id):
        if document.id == document_id and document.base_id == base_id:
            return document
    raise NotFound("There is no such document here.")


async def find_version(visit: Visit, base_id: UUID, document_id: UUID, version_id: UUID) -> DocumentVersion:
    await find_document(visit, base_id, document_id)
    for version in await rows.list_versions(visit.connection, visit.team_id, document_id, visit.person.id):
        if version.id == version_id:
            return version
    raise NotFound("There is no such version of this document.")


async def add_base(visit: Visit, name: str, wish: BaseWish) -> UUID:
    team = await team_rows.read_team(visit.connection, visit.team_id)
    name = name_in_company(team.slug, name, is_platform=team.is_platform)
    if await tool_servers.is_name_taken(visit.connection, name):
        raise Conflict(f'The name "{name}" is taken already.')
    base_id = await rows.add_base(
        visit.connection,
        team_id=visit.team_id,
        person_id=visit.person.id,
        name=name,
        description=wish.description,
        data_level=wish.data_level,
        is_combined=wish.documents is not None,
    )
    await choose_documents(visit, base_id, wish)
    await visit.record("knowledge.base_added", "bases", base_id, after={"name": name, **describe(wish)})
    return base_id


async def change_base(visit: Visit, base_id: UUID, wish: BaseWish) -> None:
    old = await find_base(visit, base_id)
    if old.is_combined != (wish.documents is not None):
        raise Invalid("A combined knowledge base has a choice of documents, and another one has none.")
    await rows.change_base(
        visit.connection,
        base_id=base_id,
        team_id=visit.team_id,
        description=wish.description,
        data_level=wish.data_level,
        enabled=wish.enabled,
    )
    await choose_documents(visit, base_id, wish)
    before = {"data_level": old.data_level, "enabled": old.enabled, "description": old.description}
    await visit.record("knowledge.base_changed", "bases", base_id, before=before, after=describe(wish))


async def choose_documents(visit: Visit, base_id: UUID, wish: BaseWish) -> None:
    if wish.documents is None:
        return
    ours = {document.id for document in await rows.list_choosable(visit.connection, visit.team_id)}
    if not ours.issuperset(wish.documents):
        raise NotFound("Your team has not got one of these documents.")
    await rows.choose_documents(visit.connection, base_id, wish.documents)


def describe(wish: BaseWish) -> dict[str, object]:
    described: dict[str, object] = {
        "description": wish.description,
        "data_level": wish.data_level,
        "enabled": wish.enabled,
    }
    if wish.documents is not None:
        described["documents"] = [str(document) for document in wish.documents]
    return described


async def remove_base(visit: Visit, base_id: UUID) -> None:
    old = await find_base(visit, base_id)
    await rows.remove_base(visit.connection, visit.team_id, base_id)
    await visit.record("knowledge.base_removed", "bases", base_id, before={"name": old.name})


async def add_document(
    visit: Visit, base_id: UUID, name: str, responsible_id: UUID | None, version: NewVersion
) -> UUID:
    base = await find_base(visit, base_id)
    if base.is_combined:
        raise Invalid("A combined knowledge base only shows documents of others. Please add it to one of those.")
    if any(document.name == name for document in await rows.list_documents(visit.connection, base_id)):
        raise Conflict(f'There is a document "{name}" already. A new version is added on its own page.')
    await check_responsible(visit, responsible_id)
    document_id = await rows.add_document(
        visit.connection, base_id=base_id, team_id=visit.team_id, name=name, responsible_id=responsible_id
    )
    after = {"name": name, "base": base.name}
    await visit.record("knowledge.document_added", "documents", document_id, after=after)
    await add_version(visit, base_id, document_id, version)
    return document_id


async def check_responsible(visit: Visit, person_id: UUID | None) -> None:
    if person_id is not None and not await rows.is_member(visit.connection, visit.team_id, person_id):
        raise NotFound("Whoever is responsible has to be in this team.")


async def change_document(
    visit: Visit, base_id: UUID, document_id: UUID, *, enabled: bool, responsible_id: UUID | None
) -> None:
    old = await find_document(visit, base_id, document_id)
    if responsible_id != old.responsible_id:
        await check_responsible(visit, responsible_id)
    values = {"enabled": enabled, "responsible_id": responsible_id}
    await rows.change_document(visit.connection, document_id=document_id, team_id=visit.team_id, **values)
    await visit.record(
        "knowledge.document_changed",
        "documents",
        document_id,
        before={"enabled": old.enabled, "responsible_id": old.responsible_id and str(old.responsible_id)},
        after={"enabled": enabled, "responsible_id": responsible_id and str(responsible_id)},
    )


async def remove_document(visit: Visit, base_id: UUID, document_id: UUID) -> None:
    old = await find_document(visit, base_id, document_id)
    await rows.remove_document(visit.connection, visit.team_id, document_id)
    before = {"name": old.name, "base": old.base}
    await visit.record("knowledge.document_removed", "documents", document_id, before=before)


async def add_version(visit: Visit, base_id: UUID, document_id: UUID, version: NewVersion) -> UUID:
    """The agent runtime reads it within seconds. It counts when a second person has approved it."""
    if not version.content:
        raise Invalid("This file is empty.")
    if len(version.content) > LARGEST_FILE:
        raise Invalid("A file can have 5 MB at most. Please divide it, or take pictures out.")
    if version.valid_from and version.valid_until and version.valid_from > version.valid_until:
        raise Invalid("It cannot end before it begins.")
    await find_document(visit, base_id, document_id)
    await rows.lock_document(visit.connection, visit.team_id, document_id)
    if await rows.is_the_same(visit.connection, document_id, version.content):
        raise Conflict("This is the same file as the newest version.")
    version_id = await rows.add_version(visit.connection, visit.team_id, document_id, visit.person.id, version)
    after = {
        "document": str(document_id),
        "file_name": version.file_name,
        "valid_from": version.valid_from and version.valid_from.isoformat(),
        "valid_until": version.valid_until and version.valid_until.isoformat(),
    }
    await visit.record("knowledge.version_added", "versions", version_id, after=after)
    return version_id


async def read_version(
    visit: Visit, base_id: UUID, document_id: UUID, version_id: UUID
) -> tuple[str, list[tuple[str, str]]]:
    """Its text, and what is different from the version that counts today."""
    version = await find_version(visit, base_id, document_id, version_id)
    text = await rows.read_text(visit.connection, visit.team_id, version_id) or ""
    current = None if version.is_current else await rows.read_current_text(visit.connection, document_id)
    return text, [] if current is None else [(kind, line) for kind, line in compare(current, text)]


async def decide(
    visit: Visit, base_id: UUID, document_id: UUID, version_id: UUID, *, is_approved: bool, reason: str
) -> None:
    version = await find_version(visit, base_id, document_id, version_id)
    if is_approved and version.is_mine:
        raise NeedsSecondPerson("You have uploaded this version, so somebody else has to approve it.")
    if is_approved and version.state != "ready":
        raise Conflict("This version could not be read yet, so nobody can approve it.")
    decision = "approved" if is_approved else "refused"
    is_decided = await rows.decide(
        visit.connection,
        version_id=version_id,
        team_id=visit.team_id,
        person_id=visit.person.id,
        decision=decision,
        reason=reason,
    )
    if not is_decided:
        raise Conflict("Somebody has decided about this version already.")
    after = {"document": str(document_id), "number": version.number, "reason": reason}
    await visit.record(f"knowledge.version_{decision}", "versions", version_id, after=after)


async def add_question(visit: Visit, base_id: UUID, question: str, document_id: UUID) -> UUID:
    await find_base(visit, base_id)
    if document_id not in {document.id for document in await rows.list_documents(visit.connection, base_id)}:
        raise NotFound("This document is not in this knowledge base.")
    question_id = await rows.add_question(
        visit.connection, base_id=base_id, team_id=visit.team_id, question=question, document_id=document_id
    )
    if question_id is None:
        raise Conflict("This question is saved already.")
    after = {"question": question, "document": str(document_id)}
    await visit.record("knowledge.question_added", "questions", question_id, after=after)
    return question_id


async def remove_question(visit: Visit, base_id: UUID, question_id: UUID) -> None:
    question = await rows.remove_question(visit.connection, visit.team_id, base_id, question_id)
    if question is None:
        raise NotFound("There is no such question.")
    await visit.record("knowledge.question_removed", "questions", question_id, before={"question": question})
