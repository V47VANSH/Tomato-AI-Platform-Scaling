"""Knowledge bases, their documents, and the versions of those."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.knowledge import Decision, FileKind, VersionState
from control_plane.domain.provider_accounts import DataLevel
from control_plane.repositories.access import Viewer


class KnowledgeBase(BaseModel):
    id: UUID
    name: str  # part of its address at the gateway
    description: str
    is_combined: bool  # a choice of documents from others
    data_level: DataLevel
    enabled: bool
    team: str
    is_ours: bool
    has_team: bool  # False: this team can ask for it
    is_mine: bool  # whoever is asking may search in it
    documents: int  # that count today
    waiting: int  # versions that somebody has to approve


class KnowledgeDocument(BaseModel):
    id: UUID
    base_id: UUID
    base: str
    name: str
    enabled: bool
    responsible_id: UUID | None
    responsible: str | None
    version: int | None  # that counts today. None: none does
    valid_until: date | None
    waiting: int  # versions that somebody has to approve
    failed: int  # versions that nobody could read
    found: int  # how often a search found it, in 30 days


class SavedQuestion(BaseModel):
    id: UUID
    question: str
    document_id: UUID
    document: str  # that it must find


class Asked(BaseModel):
    """What was asked in 30 days."""

    searches: int
    without_answer: int
    unanswered: list[str]  # the newest


class DocumentFinding(BaseModel):
    kind: str
    count: int
    example: str


class SavedAnswer(BaseModel):
    question: str
    is_found: bool


class DocumentVersion(BaseModel):
    id: UUID
    number: int
    file_name: str
    kind: FileKind
    size: int
    valid_from: date | None
    valid_until: date | None
    is_current: bool  # it counts today
    uploaded_by: str
    is_mine: bool  # so somebody else has to approve it
    uploaded_at: datetime
    state: VersionState
    problem: str
    findings: list[DocumentFinding]
    answers: list[SavedAnswer]  # to the saved questions
    decision: Decision
    decided_by: str | None
    decided_at: datetime | None
    reason: str


@dataclass(frozen=True)
class NewVersion:
    file_name: str
    kind: FileKind
    content: bytes
    valid_from: date | None
    valid_until: date | None


LIST_BASES = """
WITH known AS (SELECT control.known_things(:team_id) AS id),
  opened AS (SELECT thing_id FROM control.opened_things(:team_id)),
  mine AS (SELECT thing_id FROM control.usable_things(:team_id, :role_id, :person_id))
SELECT id, name, description, is_combined, data_level, enabled, control.name_of('team', team_id) AS team,
  team_id = :team_id AS is_ours, id IN (SELECT thing_id FROM opened) AS has_team,
  id IN (SELECT thing_id FROM mine) AS is_mine,
  (
    SELECT count(*) FROM knowledge.documents
    WHERE CASE WHEN is_combined THEN id IN (SELECT document_id FROM knowledge.chosen_documents WHERE base_id = bases.id)
      ELSE base_id = bases.id END
      AND (documents.team_id <> :team_id OR id IN (SELECT document_id FROM knowledge.current_versions)) AND enabled
  ) AS documents,
  (
    SELECT count(*) FROM knowledge.versions
    WHERE decision = 'waiting' AND state <> 'failed'
      AND document_id IN (SELECT id FROM knowledge.documents WHERE base_id = bases.id)
  ) AS waiting
FROM knowledge.bases AS bases WHERE id IN (SELECT id FROM known)
ORDER BY team_id = :team_id DESC, name
"""
ADD_BASE = """
INSERT INTO knowledge.bases (team_id, name, description, is_combined, data_level, created_by)
VALUES (:team_id, :name, :description, :is_combined, :data_level, :person_id) RETURNING id
"""
CHANGE_BASE = """
UPDATE knowledge.bases SET description = :description, data_level = :data_level, enabled = :enabled
WHERE id = :base_id AND team_id = :team_id
"""
REMOVE_BASE = "DELETE FROM knowledge.bases WHERE id = :base_id AND team_id = :team_id"
CLEAR_CHOICE = "DELETE FROM knowledge.chosen_documents WHERE base_id = :base_id"
CHOOSE = """
INSERT INTO knowledge.chosen_documents (base_id, document_id)
SELECT :base_id, id FROM unnest(cast(:documents AS uuid[])) AS id
"""

# Of documents that others have shared, only the names. Nothing else can be read here.
READ_DOCUMENTS = """
SELECT documents.id, documents.base_id, bases.name AS base, documents.name, documents.enabled, documents.responsible_id,
  control.name_of('person', documents.responsible_id) AS responsible,
  counting.number AS version, counting.valid_until,
  (
    SELECT count(*) FROM knowledge.versions
    WHERE document_id = documents.id AND decision = 'waiting' AND state <> 'failed'
  ) AS waiting,
  (
    SELECT count(*) FROM knowledge.versions
    WHERE document_id = documents.id AND decision = 'waiting' AND state = 'failed'
  ) AS failed,
  (
    SELECT count(*) FROM knowledge.searches
    WHERE documents.id = ANY (found) AND searched_at > now() - interval '30 days'
  ) AS found
FROM knowledge.documents JOIN knowledge.bases ON bases.id = documents.base_id
LEFT JOIN knowledge.current_versions AS counting ON counting.document_id = documents.id
"""
LIST_DOCUMENTS = f"""
{READ_DOCUMENTS}
WHERE documents.base_id = :base_id
  OR documents.id IN (SELECT document_id FROM knowledge.chosen_documents WHERE base_id = :base_id)
ORDER BY bases.name, documents.name
"""  # noqa: S608  every part is written in this file
LIST_CHOOSABLE = f"""
{READ_DOCUMENTS}
WHERE documents.enabled AND documents.base_id IN (SELECT thing_id FROM control.opened_things(:team_id))
ORDER BY bases.name, documents.name
"""  # noqa: S608
ADD_DOCUMENT = """
INSERT INTO knowledge.documents (base_id, team_id, name, responsible_id)
VALUES (:base_id, :team_id, :name, :responsible_id) RETURNING id
"""
CHANGE_DOCUMENT = """
UPDATE knowledge.documents SET enabled = :enabled, responsible_id = :responsible_id
WHERE id = :document_id AND team_id = :team_id
"""
REMOVE_DOCUMENT = "DELETE FROM knowledge.documents WHERE id = :document_id AND team_id = :team_id"
IS_MEMBER = "SELECT control.is_in_team('person', :team_id, :person_id)"

LIST_VERSIONS = """
SELECT id, number, file_name, kind, length(content) AS size, valid_from, valid_until,
  id IN (SELECT id FROM knowledge.current_versions) AS is_current,
  control.name_of('person', uploaded_by) AS uploaded_by, uploaded_by = :person_id AS is_mine, uploaded_at,
  state, problem, findings, answers, decision, control.name_of('person', decided_by) AS decided_by, decided_at, reason
FROM knowledge.versions WHERE document_id = :document_id AND team_id = :team_id
ORDER BY number DESC
"""
IS_THE_SAME = """
SELECT content = :content FROM knowledge.versions
WHERE document_id = :document_id AND decision <> 'refused' ORDER BY number DESC LIMIT 1
"""
# The document is locked, so two people who upload at the same moment get different numbers.
LOCK_DOCUMENT = "SELECT id FROM knowledge.documents WHERE id = :document_id AND team_id = :team_id FOR UPDATE"
ADD_VERSION = """
INSERT INTO knowledge.versions (
  document_id, team_id, number, file_name, kind, content, valid_from, valid_until, uploaded_by
) VALUES (
  :document_id, :team_id,
  (SELECT coalesce(max(number), 0) + 1 FROM knowledge.versions WHERE document_id = :document_id),
  :file_name, :kind, :content, :valid_from, :valid_until, :person_id
) RETURNING id
"""
READ_TEXT = "SELECT text FROM knowledge.versions WHERE id = :version_id AND team_id = :team_id"
READ_CURRENT_TEXT = """
SELECT text FROM knowledge.versions
WHERE id = (SELECT id FROM knowledge.current_versions WHERE document_id = :document_id)
"""
DECIDE = """
UPDATE knowledge.versions
SET decision = :decision, decided_by = :person_id, decided_at = now(), reason = :reason
WHERE id = :version_id AND team_id = :team_id AND decision = 'waiting' RETURNING id
"""

LIST_QUESTIONS = """
SELECT questions.id, question, document_id, documents.name AS document
FROM knowledge.questions JOIN knowledge.documents ON documents.id = document_id
WHERE questions.base_id = :base_id ORDER BY question
"""
ADD_QUESTION = """
INSERT INTO knowledge.questions (base_id, team_id, question, document_id)
VALUES (:base_id, :team_id, :question, :document_id)
ON CONFLICT (base_id, question) DO NOTHING RETURNING id
"""
REMOVE_QUESTION = """
DELETE FROM knowledge.questions WHERE id = :question_id AND base_id = :base_id AND team_id = :team_id RETURNING question
"""
READ_ASKED = """
SELECT count(*) AS searches, count(*) FILTER (WHERE found = '{}') AS without_answer,
  ARRAY(
    SELECT question FROM knowledge.searches
    WHERE base_id = :base_id AND found = '{}' AND searched_at > now() - interval '30 days'
    GROUP BY question ORDER BY max(searched_at) DESC LIMIT 20
  ) AS unanswered
FROM knowledge.searches WHERE base_id = :base_id AND searched_at > now() - interval '30 days'
"""


async def list_bases(connection: AsyncConnection, viewer: Viewer) -> list[KnowledgeBase]:
    """Those of this team, and those of others that it knows."""
    rows = await connection.execute(text(LIST_BASES), vars(viewer))
    return [KnowledgeBase(**row) for row in rows.mappings()]


async def add_base(connection: AsyncConnection, **values: object) -> UUID:
    base_id: UUID = (await connection.execute(text(ADD_BASE), values)).scalar_one()
    return base_id


async def change_base(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(CHANGE_BASE), values)


async def remove_base(connection: AsyncConnection, team_id: UUID, base_id: UUID) -> None:
    await connection.execute(text(REMOVE_BASE), {"team_id": team_id, "base_id": base_id})


async def choose_documents(connection: AsyncConnection, base_id: UUID, documents: Sequence[UUID]) -> None:
    await connection.execute(text(CLEAR_CHOICE), {"base_id": base_id})
    await connection.execute(text(CHOOSE), {"base_id": base_id, "documents": list(documents)})


async def list_documents(connection: AsyncConnection, base_id: UUID) -> list[KnowledgeDocument]:
    rows = await connection.execute(text(LIST_DOCUMENTS), {"base_id": base_id})
    return [KnowledgeDocument(**row) for row in rows.mappings()]


async def list_choosable(connection: AsyncConnection, team_id: UUID) -> list[KnowledgeDocument]:
    """Every document that this team can put into a combined base."""
    rows = await connection.execute(text(LIST_CHOOSABLE), {"team_id": team_id})
    return [KnowledgeDocument(**row) for row in rows.mappings()]


async def add_document(connection: AsyncConnection, **values: object) -> UUID:
    document_id: UUID = (await connection.execute(text(ADD_DOCUMENT), values)).scalar_one()
    return document_id


async def change_document(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(CHANGE_DOCUMENT), values)


async def remove_document(connection: AsyncConnection, team_id: UUID, document_id: UUID) -> None:
    await connection.execute(text(REMOVE_DOCUMENT), {"team_id": team_id, "document_id": document_id})


async def is_member(connection: AsyncConnection, team_id: UUID, person_id: UUID) -> bool:
    values = {"team_id": team_id, "person_id": person_id}
    found: bool = (await connection.execute(text(IS_MEMBER), values)).scalar_one()
    return found


async def list_versions(
    connection: AsyncConnection, team_id: UUID, document_id: UUID, person_id: UUID
) -> list[DocumentVersion]:
    """The newest first."""
    values = {"team_id": team_id, "document_id": document_id, "person_id": person_id}
    return [DocumentVersion(**row) for row in (await connection.execute(text(LIST_VERSIONS), values)).mappings()]


async def lock_document(connection: AsyncConnection, team_id: UUID, document_id: UUID) -> None:
    await connection.execute(text(LOCK_DOCUMENT), {"team_id": team_id, "document_id": document_id})


async def is_the_same(connection: AsyncConnection, document_id: UUID, content: bytes) -> bool:
    """As the newest version that nobody has refused."""
    values = {"document_id": document_id, "content": content}
    return bool((await connection.execute(text(IS_THE_SAME), values)).scalar_one_or_none())


async def add_version(
    connection: AsyncConnection, team_id: UUID, document_id: UUID, person_id: UUID, version: NewVersion
) -> UUID:
    values = {"team_id": team_id, "document_id": document_id, "person_id": person_id, **vars(version)}
    version_id: UUID = (await connection.execute(text(ADD_VERSION), values)).scalar_one()
    return version_id


async def read_text(connection: AsyncConnection, team_id: UUID, version_id: UUID) -> str | None:
    found = await connection.execute(text(READ_TEXT), {"team_id": team_id, "version_id": version_id})
    written: str | None = found.scalar_one_or_none()
    return written


async def read_current_text(connection: AsyncConnection, document_id: UUID) -> str | None:
    """Of the version that counts today. None: none does."""
    found = await connection.execute(text(READ_CURRENT_TEXT), {"document_id": document_id})
    written: str | None = found.scalar_one_or_none()
    return written


async def decide(connection: AsyncConnection, **values: object) -> bool:
    """False: somebody else was quicker."""
    return (await connection.execute(text(DECIDE), values)).one_or_none() is not None


async def list_questions(connection: AsyncConnection, base_id: UUID) -> list[SavedQuestion]:
    rows = await connection.execute(text(LIST_QUESTIONS), {"base_id": base_id})
    return [SavedQuestion(**row) for row in rows.mappings()]


async def add_question(connection: AsyncConnection, **values: object) -> UUID | None:
    """None: it is there already."""
    question_id: UUID | None = (await connection.execute(text(ADD_QUESTION), values)).scalar_one_or_none()
    return question_id


async def remove_question(connection: AsyncConnection, team_id: UUID, base_id: UUID, question_id: UUID) -> str | None:
    values = {"team_id": team_id, "base_id": base_id, "question_id": question_id}
    question: str | None = (await connection.execute(text(REMOVE_QUESTION), values)).scalar_one_or_none()
    return question


async def read_asked(connection: AsyncConnection, base_id: UUID) -> Asked:
    return Asked(**(await connection.execute(text(READ_ASKED), {"base_id": base_id})).mappings().one())
