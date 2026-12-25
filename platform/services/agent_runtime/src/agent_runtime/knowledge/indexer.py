"""Makes uploaded documents ready for a search, one after another."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from agent_runtime.embedder import Embedder
from agent_runtime.knowledge import storage
from agent_runtime.knowledge.findings import look_through
from agent_runtime.knowledge.passages import cut
from agent_runtime.knowledge.reader import CannotRead
from agent_runtime.knowledge.reading import read_file
from agent_runtime.knowledge.search import LEAST_LIKENESS, MOST_PASSAGES
from agent_runtime.knowledge.storage import NewVersion, Trial

logger = logging.getLogger(__name__)

REST_SECONDS = 1.0  # between two looks at an empty queue
LONGER_REST_SECONDS = 15.0  # after a failure of something else, such as the embedder
MOST_PASSAGES_IN_A_DOCUMENT = 5000
FOUND_ONE = (
    "There is a password or a key in this file: {example} Everybody who may search here would get it. Please take "
    "it out, change it where it is used, and upload the file again."
)


class Indexer:
    def __init__(self, database: AsyncEngine, embedder: Embedder) -> None:
        self._database = database
        self._embedder = embedder

    async def run(self) -> None:
        """Until it is cancelled."""
        while True:
            try:
                rest = 0.0 if await self.take_one() else REST_SECONDS
            except Exception:
                # The version stays as "reading", and is begun again after ten minutes.
                logger.exception("a document could not be made ready")
                rest = LONGER_REST_SECONDS
            await asyncio.sleep(rest)

    async def take_one(self) -> bool:
        """False: nothing waits."""
        async with self._database.begin() as connection:
            version = await storage.take_version(connection)
        if version is None:
            return False
        try:
            await self._make_ready(version)
        except CannotRead as problem:
            async with self._database.begin() as connection:
                await storage.fail(connection, version.id, str(problem))
        logger.info("a document was read", extra={"version_id": str(version.id)})
        return True

    async def _make_ready(self, version: NewVersion) -> None:
        sections = await read_file(version.kind, version.content)
        whole = "\n\n".join(f"{section.heading}\n{section.text}".strip() for section in sections)
        findings = look_through(whole)
        if secret := next((finding for finding in findings if finding.kind == "secret"), None):
            raise CannotRead(FOUND_ONE.format(example=secret.example))
        passages = cut(sections)
        if len(passages) > MOST_PASSAGES_IN_A_DOCUMENT:
            raise CannotRead("This document is too long. Please divide it.")
        # With its place in front, a passage is understood better: "It is paid in full" says nothing alone.
        texts = [f"{version.document}. {passage.heading}\n{passage.text}" for passage in passages]
        meanings = await self._embedder.embed("passage", texts)
        async with self._database.begin() as connection:
            await storage.keep_passages(connection, version.id, passages, meanings)
            answers = await self._ask_saved_questions(connection, version)
            await storage.finish(connection, version.id, whole, findings, answers)

    async def _ask_saved_questions(self, connection: AsyncConnection, version: NewVersion) -> list[dict[str, object]]:
        """As if this version counted already. Whoever approves it sees what would not be found any more."""
        questions = await storage.list_questions(connection, version)
        if not questions:
            return []
        meanings = await self._embedder.embed("question", [one.question for one in questions])
        trial = Trial(version.id, version.document_id)
        answers: list[dict[str, object]] = []
        for one, meaning in zip(questions, meanings, strict=True):
            hits = await storage.search(
                connection,
                one.base_id,
                one.question,
                meaning,
                most=MOST_PASSAGES,
                least_likeness=LEAST_LIKENESS,
                trial=trial,
            )
            is_found = any(hit.document_id == one.document_id for hit in hits)
            answers.append({"question": one.question, "is_found": is_found})
        return answers
