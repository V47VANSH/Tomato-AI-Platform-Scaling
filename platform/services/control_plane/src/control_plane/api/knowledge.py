"""Knowledge bases: documents of the company that agents, programs and people can search."""

from base64 import b64decode
from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints, model_validator

from control_plane.api.forms import Created, Slug
from control_plane.api.team_access import TeamRules
from control_plane.domain.knowledge import LARGEST_FILE, kind_of
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Invalid
from control_plane.domain.provider_accounts import DataLevel
from control_plane.repositories import knowledge as rows
from control_plane.repositories.knowledge import NewVersion
from control_plane.services import knowledge
from control_plane.services.access import look_as
from control_plane.services.knowledge import BaseWish
from control_plane.services.visit import Visit

DocumentName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
FileName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
SavedQuestionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
AboutIt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


# The file, written as base64. We look at every letter ourselves: the usual decoder skips what is none.
# An empty one fits, so that people read "This file is empty", and not that something has a wrong form.
FileContent = Annotated[str, StringConstraints(max_length=LARGEST_FILE * 3 // 2, pattern=r"^[A-Za-z0-9+/]*={0,2}$")]


class KnowledgeBaseForm(BaseModel):
    description: AboutIt  # a model reads it, to know when to look here
    data_level: DataLevel = "internal"  # of what is written in it
    enabled: bool = True
    documents: Annotated[list[UUID], Field(min_length=1, max_length=500)] | None = None  # only for a combined one

    def as_wish(self) -> BaseWish:
        return BaseWish(self.description, self.data_level, self.enabled, self.documents)


class NewKnowledgeBase(KnowledgeBaseForm):
    name: Slug  # for a team, its own name is put in front


class KnowledgeInside(BaseModel):
    documents: list[rows.KnowledgeDocument]
    questions: list[rows.SavedQuestion]
    asked: rows.Asked


class NewDocumentVersion(BaseModel):
    file_name: FileName
    content: FileContent
    valid_from: date | None = None  # None: as soon as it is approved
    valid_until: date | None = None  # its last day. None: it has no end

    def as_version(self) -> NewVersion:
        try:
            content = b64decode(self.content)
        except ValueError as error:
            raise Invalid("The file did not arrive as a whole. Please try again.") from error
        return NewVersion(self.file_name, kind_of(self.file_name), content, self.valid_from, self.valid_until)


class NewKnowledgeDocument(NewDocumentVersion):
    name: DocumentName
    responsible_id: UUID | None = None


class KnowledgeDocumentForm(BaseModel):
    enabled: bool
    responsible_id: UUID | None


class ChangedLine(BaseModel):
    kind: Literal["same", "removed", "added"]
    text: str


class VersionText(BaseModel):
    text: str
    changes: list[ChangedLine]  # from the version that counts today. Empty: there is none, or nothing is different


class VersionDecision(BaseModel):
    is_approved: bool
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @model_validator(mode="after")
    def says_why_not(self) -> Self:
        if not self.is_approved and not self.reason:
            raise ValueError("Please say why not.")
        return self


class NewSavedQuestion(BaseModel):
    question: SavedQuestionText
    document_id: UUID  # that it must find


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["knowledge"])
    may_edit = rules.may(Permission.KNOWLEDGE_EDIT)
    one = "/knowledge/{base_id}"
    document = f"{one}/documents/{{document_id}}"

    @router.get("/knowledge")
    async def list_knowledge_bases(visit: Annotated[Visit, rules.may_look]) -> list[rows.KnowledgeBase]:
        """Those of this team, and those of others that it knows."""
        return await rows.list_bases(visit.connection, look_as(visit))

    @router.post("/knowledge", status_code=201)
    async def add_knowledge_base(visit: Annotated[Visit, may_edit], form: NewKnowledgeBase) -> Created:
        return Created(id=await knowledge.add_base(visit, form.name, form.as_wish()))

    @router.get("/knowledge-documents")
    async def list_choosable_documents(visit: Annotated[Visit, rules.may_belong]) -> list[rows.KnowledgeDocument]:
        """Everything that this team can put into a combined knowledge base."""
        return await rows.list_choosable(visit.connection, visit.team_id)

    @router.get(one)
    async def read_knowledge_base(visit: Annotated[Visit, rules.may_belong], base_id: UUID) -> KnowledgeInside:
        """What is in one of this team."""
        await knowledge.find_base(visit, base_id)
        return KnowledgeInside(
            documents=await rows.list_documents(visit.connection, base_id),
            questions=await rows.list_questions(visit.connection, base_id),
            asked=await rows.read_asked(visit.connection, base_id),
        )

    @router.put(one, status_code=204)
    async def change_knowledge_base(visit: Annotated[Visit, may_edit], base_id: UUID, form: KnowledgeBaseForm) -> None:
        await knowledge.change_base(visit, base_id, form.as_wish())

    @router.delete(one, status_code=204)
    async def remove_knowledge_base(visit: Annotated[Visit, may_edit], base_id: UUID) -> None:
        """With all its documents."""
        await knowledge.remove_base(visit, base_id)

    @router.post(f"{one}/documents", status_code=201)
    async def add_document(visit: Annotated[Visit, may_edit], base_id: UUID, form: NewKnowledgeDocument) -> Created:
        """It counts when a second person has approved it."""
        version = form.as_version()
        return Created(id=await knowledge.add_document(visit, base_id, form.name, form.responsible_id, version))

    @router.put(document, status_code=204)
    async def change_document(
        visit: Annotated[Visit, may_edit], base_id: UUID, document_id: UUID, form: KnowledgeDocumentForm
    ) -> None:
        await knowledge.change_document(
            visit, base_id, document_id, enabled=form.enabled, responsible_id=form.responsible_id
        )

    @router.delete(document, status_code=204)
    async def remove_document(visit: Annotated[Visit, may_edit], base_id: UUID, document_id: UUID) -> None:
        """With all its versions."""
        await knowledge.remove_document(visit, base_id, document_id)

    @router.get(f"{document}/versions")
    async def list_document_versions(
        visit: Annotated[Visit, rules.may_belong], base_id: UUID, document_id: UUID
    ) -> list[rows.DocumentVersion]:
        await knowledge.find_document(visit, base_id, document_id)
        return await rows.list_versions(visit.connection, visit.team_id, document_id, visit.person.id)

    @router.post(f"{document}/versions", status_code=201)
    async def add_document_version(
        visit: Annotated[Visit, may_edit], base_id: UUID, document_id: UUID, form: NewDocumentVersion
    ) -> Created:
        """Until somebody has approved it, everybody still finds the old one."""
        return Created(id=await knowledge.add_version(visit, base_id, document_id, form.as_version()))

    @router.get(f"{document}/versions/{{version_id}}")
    async def read_document_version(
        visit: Annotated[Visit, rules.may_belong], base_id: UUID, document_id: UUID, version_id: UUID
    ) -> VersionText:
        """What a search can find in it, and what is different from the version that counts today."""
        text, changes = await knowledge.read_version(visit, base_id, document_id, version_id)
        return VersionText.model_validate(
            {"text": text, "changes": [{"kind": kind, "text": line} for kind, line in changes]}
        )

    @router.put(f"{document}/versions/{{version_id}}", status_code=204)
    async def decide_about_document_version(
        visit: Annotated[Visit, may_edit], base_id: UUID, document_id: UUID, version_id: UUID, form: VersionDecision
    ) -> None:
        """Approve, or refuse with a reason. Nobody approves what they have uploaded themselves."""
        await knowledge.decide(
            visit, base_id, document_id, version_id, is_approved=form.is_approved, reason=form.reason
        )

    @router.post(f"{one}/questions", status_code=201)
    async def save_question(visit: Annotated[Visit, may_edit], base_id: UUID, form: NewSavedQuestion) -> Created:
        """It is asked again before each new version counts."""
        return Created(id=await knowledge.add_question(visit, base_id, form.question, form.document_id))

    @router.delete(f"{one}/questions/{{question_id}}", status_code=204)
    async def remove_question(visit: Annotated[Visit, may_edit], base_id: UUID, question_id: UUID) -> None:
        await knowledge.remove_question(visit, base_id, question_id)

    return router
