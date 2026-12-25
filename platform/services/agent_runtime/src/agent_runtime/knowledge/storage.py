"""What the agent runtime reads and writes about documents."""

import json
from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_runtime.embedder import Meaning
from agent_runtime.knowledge.findings import Finding
from agent_runtime.knowledge.passages import Passage

# One that somebody began ten minutes ago and did not finish is begun again: that process is gone.
TAKE_VERSION = """
UPDATE knowledge.versions SET state = 'reading', begun_at = now()
WHERE id = (
  SELECT id FROM knowledge.versions
  WHERE state = 'queued' OR (state = 'reading' AND begun_at < now() - interval '10 minutes')
  ORDER BY uploaded_at LIMIT 1 FOR UPDATE SKIP LOCKED
)
RETURNING id, document_id, kind, content,
  (SELECT name FROM knowledge.documents WHERE documents.id = document_id) AS document,
  (SELECT base_id FROM knowledge.documents WHERE documents.id = document_id) AS base_id
"""
FORGET_PASSAGES = "DELETE FROM knowledge.passages WHERE version_id = :version_id"
ADD_PASSAGES = """
INSERT INTO knowledge.passages (version_id, position, heading, text, model, meaning)
VALUES (:version_id, :position, :heading, :text, :model, cast(:meaning AS vector))
"""
FINISH = """
UPDATE knowledge.versions SET state = 'ready', problem = '', text = :text, findings = :findings, answers = :answers
WHERE id = :version_id
"""
FAIL = "UPDATE knowledge.versions SET state = 'failed', problem = :problem WHERE id = :version_id"

# The questions of the base itself, and of every combined one with this document in it.
LIST_QUESTIONS = """
SELECT DISTINCT base_id, question, document_id FROM knowledge.questions
WHERE base_id = :base_id
  OR base_id IN (SELECT base_id FROM knowledge.chosen_documents WHERE document_id = :document_id)
ORDER BY question
"""

FIND_BASE = """
SELECT id FROM knowledge.bases WHERE id = :base_id AND enabled AND control.team_has(id, :team_id)
"""

# Two ways to find something: by what it means, and by its words, for "rule 7.2" and names that no model knows. Each way
# gives its best 30 passages, and a passage that is high up in both lists wins ("reciprocal rank fusion").
#
# trial: a version that nobody has approved yet, in place of the one that counts. Only for the saved questions.
SEARCH = """
WITH documents AS (
  SELECT id FROM knowledge.documents WHERE base_id = :base_id AND enabled
  UNION
  SELECT documents.id
  FROM knowledge.chosen_documents AS chosen
  JOIN knowledge.bases AS combined ON combined.id = chosen.base_id
  JOIN knowledge.documents ON documents.id = chosen.document_id AND documents.enabled
  -- A team that lost a base loses its documents in this place too.
  WHERE chosen.base_id = :base_id AND control.team_has(documents.base_id, combined.team_id)
), counting AS (
  SELECT id, document_id FROM knowledge.current_versions
  WHERE document_id IN (SELECT id FROM documents) AND document_id IS DISTINCT FROM CAST(:trial_document AS uuid)
  UNION ALL
  SELECT CAST(:trial AS uuid), CAST(:trial_document AS uuid) WHERE CAST(:trial AS uuid) IS NOT NULL
), by_meaning AS (
  SELECT id, row_number() OVER (ORDER BY distance) AS place, 1 - distance AS likeness
  FROM (
    SELECT passages.id, passages.meaning <=> CAST(:meaning AS vector) AS distance
    FROM knowledge.passages JOIN counting ON counting.id = passages.version_id
    WHERE passages.model = :model
    ORDER BY distance LIMIT 30
  ) AS nearest
), by_words AS (
  SELECT id, row_number() OVER (ORDER BY rank DESC, id) AS place
  FROM (
    SELECT passages.id, ts_rank_cd(passages.words, wanted) AS rank
    FROM knowledge.passages JOIN counting ON counting.id = passages.version_id,
      LATERAL (SELECT replace(plainto_tsquery('english', :question)::text, '&', '|')::tsquery AS wanted) AS query
    WHERE passages.words @@ wanted
    ORDER BY rank DESC, id LIMIT 30
  ) AS matching
)
SELECT passages.id, documents.id AS document_id, documents.name AS document, versions.number AS version,
  passages.heading, passages.text, coalesce(by_meaning.likeness, 0) AS likeness, by_words.id IS NOT NULL AS has_words
FROM by_meaning FULL JOIN by_words USING (id)
JOIN knowledge.passages USING (id)
JOIN knowledge.versions ON versions.id = passages.version_id
JOIN knowledge.documents ON documents.id = versions.document_id
WHERE coalesce(by_meaning.likeness, 0) >= :least_likeness OR by_words.id IS NOT NULL
ORDER BY coalesce(1.0 / (60 + by_meaning.place), 0) + coalesce(1.0 / (60 + by_words.place), 0) DESC, passages.id
LIMIT :most
"""
NOTE_SEARCH = """
INSERT INTO knowledge.searches (base_id, asked_by_team, application, question, found, took_ms)
VALUES (:base_id, :team_id, :application, :question, :found, :took_ms)
"""
FORGET_SEARCHES = "DELETE FROM knowledge.searches WHERE searched_at < now() - interval '90 days'"


@dataclass(frozen=True)
class NewVersion:
    id: UUID
    document_id: UUID
    kind: str
    content: bytes
    document: str
    base_id: UUID


@dataclass(frozen=True)
class SavedQuestion:
    base_id: UUID
    question: str
    document_id: UUID  # that it must find


@dataclass(frozen=True)
class Trial:
    """A version that takes the place of the one that counts, for a moment."""

    version_id: UUID
    document_id: UUID


@dataclass(frozen=True)
class Hit:
    id: UUID
    document_id: UUID
    document: str
    version: int
    heading: str
    text: str
    likeness: float  # of its meaning to that of the question, up to 1
    has_words: bool  # it has words of the question


async def take_version(connection: AsyncConnection) -> NewVersion | None:
    row = (await connection.execute(text(TAKE_VERSION))).mappings().one_or_none()
    return None if row is None else NewVersion(**row)


async def keep_passages(
    connection: AsyncConnection, version_id: UUID, passages: list[Passage], meanings: list[Meaning]
) -> None:
    await connection.execute(text(FORGET_PASSAGES), {"version_id": version_id})
    rows = [
        {
            "version_id": version_id,
            "position": position,
            "heading": passage.heading,
            "text": passage.text,
            "model": meaning.model,
            "meaning": write_vector(meaning.vector),
        }
        for position, (passage, meaning) in enumerate(zip(passages, meanings, strict=True))
    ]
    await connection.execute(text(ADD_PASSAGES), rows)


async def finish(
    connection: AsyncConnection, version_id: UUID, whole: str, findings: list[Finding], answers: list[dict[str, object]]
) -> None:
    values = {
        "version_id": version_id,
        "text": whole,
        "findings": json.dumps([asdict(finding) for finding in findings]),
        "answers": json.dumps(answers),
    }
    await connection.execute(text(FINISH), values)


async def fail(connection: AsyncConnection, version_id: UUID, problem: str) -> None:
    await connection.execute(text(FAIL), {"version_id": version_id, "problem": problem})


async def list_questions(connection: AsyncConnection, version: NewVersion) -> list[SavedQuestion]:
    values = {"base_id": version.base_id, "document_id": version.document_id}
    return [SavedQuestion(**row) for row in (await connection.execute(text(LIST_QUESTIONS), values)).mappings()]


async def may_search(connection: AsyncConnection, base_id: UUID, team_id: UUID) -> bool:
    values = {"base_id": base_id, "team_id": team_id}
    return (await connection.execute(text(FIND_BASE), values)).one_or_none() is not None


async def search(
    connection: AsyncConnection,
    base_id: UUID,
    question: str,
    meaning: Meaning,
    *,
    most: int,
    least_likeness: float,
    trial: Trial | None = None,
) -> list[Hit]:
    values = {
        "base_id": base_id,
        "question": question,
        "model": meaning.model,
        "meaning": write_vector(meaning.vector),
        "most": most,
        "least_likeness": least_likeness,
        "trial": trial and trial.version_id,
        "trial_document": trial and trial.document_id,
    }
    return [Hit(**row) for row in (await connection.execute(text(SEARCH), values)).mappings()]


async def note_search(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(NOTE_SEARCH), values)


async def forget_old_searches(connection: AsyncConnection) -> None:
    await connection.execute(text(FORGET_SEARCHES))


def write_vector(numbers: list[float]) -> str:
    """The way pgvector reads one: [0.1,0.2]"""
    return "[" + ",".join(map(str, numbers)) + "]"
