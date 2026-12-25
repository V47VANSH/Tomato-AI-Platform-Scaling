"""Saved prompts: who may write a version, and who decides which one callers get."""

from collections.abc import Mapping
from uuid import UUID

from pydantic import BaseModel

from control_plane.domain.change_requests import Release
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.domain.prompts import PRODUCTION, PromptText, check_size, find_variables
from control_plane.domain.provider_accounts import name_in_company
from control_plane.repositories import change_requests as request_rows
from control_plane.repositories import prompts as rows
from control_plane.repositories import teams as team_rows
from control_plane.repositories.agents import is_name_taken
from control_plane.repositories.prompts import Prompt, PromptLabel, PromptVersion
from control_plane.services.access import look_as
from control_plane.services.visit import Visit


class PromptInside(BaseModel):
    release_needs_approval: bool
    labels: list[PromptLabel]  # "production" first
    versions: list[PromptVersion]  # the newest first


async def find_prompt(visit: Visit, prompt_id: UUID) -> Prompt:
    for prompt in await rows.list_prompts(visit.connection, look_as(visit)):
        if prompt.id == prompt_id and prompt.is_ours:
            return prompt
    raise NotFound("There is no such prompt in this team.")


async def find_version(visit: Visit, prompt_id: UUID, version_id: UUID) -> PromptVersion:
    for version in await rows.list_versions(visit.connection, visit.team_id, prompt_id):
        if version.id == version_id:
            return version
    raise NotFound("There is no such version of this prompt.")


async def look_inside(visit: Visit, prompt_id: UUID) -> PromptInside:
    await find_prompt(visit, prompt_id)
    return PromptInside(
        release_needs_approval=await rows.release_needs_approval(visit.connection, visit.team_id),
        labels=await rows.list_labels(visit.connection, visit.team_id, prompt_id),
        versions=await rows.list_versions(visit.connection, visit.team_id, prompt_id),
    )


async def add_prompt(visit: Visit, name: str, description: str) -> UUID:
    team = await team_rows.read_team(visit.connection, visit.team_id)
    name = name_in_company(team.slug, name, is_platform=team.is_platform)
    if await is_name_taken(visit.connection, "prompt", name):
        raise Conflict(f'The name "{name}" is taken already.')
    prompt_id = await rows.add_prompt(visit.connection, visit.team_id, name, description)
    await visit.record("prompt.created", "prompts", prompt_id, after={"name": name, "description": description})
    return prompt_id


async def change_prompt(visit: Visit, prompt_id: UUID, description: str) -> None:
    old = await find_prompt(visit, prompt_id)
    await rows.change_prompt(visit.connection, visit.team_id, prompt_id, description)
    before, after = {"description": old.description}, {"name": old.name, "description": description}
    await visit.record("prompt.changed", "prompts", prompt_id, before=before, after=after)


async def remove_prompt(visit: Visit, prompt_id: UUID) -> None:
    """With all versions. Programs that still ask for it get an error, so with a live one it is a matter of releases."""
    old = await find_prompt(visit, prompt_id)
    if old.live_number is not None:
        visit.access.check(Permission.RELEASES_PUBLISH)
    await rows.remove_prompt(visit.connection, visit.team_id, prompt_id)
    await visit.record("prompt.removed", "prompts", prompt_id, before={"name": old.name, "versions": old.versions})


async def add_version(visit: Visit, prompt_id: UUID, text: PromptText, usual: Mapping[str, str], note: str) -> UUID:
    """Nobody gets it until a label points to it, or a caller names its number."""
    check_size(text)
    prompt = await find_prompt(visit, prompt_id)
    variables = find_variables(text.messages, usual)
    version_id, number = await rows.add_version(
        visit.connection, visit.team_id, prompt_id, visit.person.id, text, variables, note
    )
    after = {"prompt": prompt.name, "number": number, "note": note, **text.model_dump(exclude_none=True)}
    await visit.record("prompt.version_added", "prompt_versions", version_id, after=after)
    return version_id


async def set_label(visit: Visit, prompt_id: UUID, label: str, version_id: UUID) -> None:
    if label == PRODUCTION:
        raise Invalid('"production" is moved by a release.')
    await move_label(visit, prompt_id, label, version_id, "prompt.label_moved")


async def remove_label(visit: Visit, prompt_id: UUID, label: str) -> None:
    prompt = await find_prompt(visit, prompt_id)
    if label == PRODUCTION:
        raise Invalid('"production" is moved by a release, and stays.')
    old = await number_of(visit, prompt_id, label)
    if old is None:
        raise NotFound("There is no such label.")
    await rows.remove_label(visit.connection, visit.team_id, prompt_id, label)
    before = {"prompt": prompt.name, "label": label, "number": old}
    await visit.record("prompt.label_removed", "prompts", prompt_id, before=before)


async def number_of(visit: Visit, prompt_id: UUID, label: str) -> int | None:
    """Which version has this label now."""
    labels = await rows.list_labels(visit.connection, visit.team_id, prompt_id)
    return next((one.number for one in labels if one.label == label), None)


async def move_label(visit: Visit, prompt_id: UUID, label: str, version_id: UUID, action: str) -> None:
    prompt, version = await find_prompt(visit, prompt_id), await find_version(visit, prompt_id, version_id)
    old = await number_of(visit, prompt_id, label)
    if old == version.number:
        raise Conflict(f'"{label}" is this version already.')
    await rows.set_label(visit.connection, visit.team_id, prompt_id, visit.person.id, label, version_id)
    before = {"prompt": prompt.name, "label": label, "number": old}
    await visit.record(action, "prompts", prompt_id, before=before, after=before | {"number": version.number})


async def release(visit: Visit, prompt_id: UUID, version_id: UUID, note: str) -> UUID | None:
    """From now on this version is in production. If the team wants a second person for it, return the id of the request
    that somebody else has to approve."""
    if not await rows.release_needs_approval(visit.connection, visit.team_id):
        await move_label(visit, prompt_id, PRODUCTION, version_id, "prompt.released")
        return None
    prompt, version = await find_prompt(visit, prompt_id), await find_version(visit, prompt_id, version_id)
    if prompt.live_number == version.number:
        raise Conflict(f'"{PRODUCTION}" is this version already.')
    wish = Release(
        prompt_id=prompt_id,
        name=prompt.name,
        version_id=version_id,
        number=version.number,
        from_number=prompt.live_number,
    )
    request_id = await request_rows.add_request(
        visit.connection, visit.team_id, visit.person.id, wish, note, decided_in=visit.team_id
    )
    if request_id is None:
        raise Conflict("Another version of this prompt waits for an approval. Decide about it or withdraw it first.")
    after = {**wish.model_dump(mode="json"), "note": note}
    await visit.record("request.created", "change_requests", request_id, after=after)
    return request_id


async def release_as_asked(visit: Visit, wish: Release) -> None:
    if await number_of(visit, wish.prompt_id, PRODUCTION) != wish.from_number:
        raise Conflict(
            "Another version went live after they asked, so this is not the step you see. Refuse it instead."
        )
    await move_label(visit, wish.prompt_id, PRODUCTION, wish.version_id, "prompt.released")


async def set_release_rule(visit: Visit, *, needs_approval: bool) -> None:
    before = await rows.release_needs_approval(visit.connection, visit.team_id)
    if before == needs_approval:
        return
    await rows.set_release_rule(visit.connection, visit.team_id, needs_approval=needs_approval)
    old, new = {"release_needs_approval": before}, {"release_needs_approval": needs_approval}
    await visit.record("team.release_rule_changed", "teams", visit.team_id, before=old, after=new)
