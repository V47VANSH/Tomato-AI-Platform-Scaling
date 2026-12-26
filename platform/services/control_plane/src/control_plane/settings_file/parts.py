"""The parts of the file. Each one says what is there now, and how one item is added, changed and removed.

They call the same functions as the pages of the console. So a file can do nothing that its reader could not do by hand,
and every change stands in the audit log in the usual way.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any, ClassVar
from uuid import UUID

from pydantic import BaseModel, ValidationError

from control_plane.domain.checks import GuardrailCheck
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Invalid
from control_plane.domain.provider_accounts import name_in_company
from control_plane.repositories import agents as agent_rows
from control_plane.repositories import applications as application_rows
from control_plane.repositories import guardrails as guardrail_rows
from control_plane.repositories import kept as kept_rows
from control_plane.repositories import limits as limit_rows
from control_plane.repositories import members as member_rows
from control_plane.repositories import routes as route_rows
from control_plane.repositories import skills as skill_rows
from control_plane.repositories import teams as team_rows
from control_plane.repositories import tool_rules as tool_rule_rows
from control_plane.repositories.guardrails import NewGroup, NewPolicy
from control_plane.repositories.routes import NewRoute, NewShadow, NewTarget
from control_plane.services import applications, guardrails, kept, limits, routes, skills, tool_rules
from control_plane.services.access import look_as
from control_plane.services.skills import SkillWish
from control_plane.services.visit import Visit
from control_plane.settings_file.document import (
    ApplicationItem,
    CheckItem,
    GroupItem,
    LimitItem,
    PolicyItem,
    RouteItem,
    ShadowItem,
    SkillItem,
    TargetItem,
    ToolRuleItem,
)


class Part[Item: BaseModel](ABC):
    name: ClassVar[str]  # in the file
    needs: ClassVar[Permission]  # the same as the page

    @abstractmethod
    async def read(self, visit: Visit) -> dict[str, tuple[UUID, Item]]:
        """What the team has now, by name. Only its own, not what others share with it."""

    @abstractmethod
    async def add(self, visit: Visit, item: Item) -> None: ...

    @abstractmethod
    async def change(self, visit: Visit, item_id: UUID, item: Item) -> None: ...

    @abstractmethod
    async def remove(self, visit: Visit, item_id: UUID) -> None: ...


def pick[Item: BaseModel](kind: type[Item], source: object) -> Item:
    """An item with those fields of the source that it has too."""
    return kind(**{name: getattr(source, name) for name in kind.model_fields})


def find_id(ids: Mapping[str, UUID], name: str, what: str) -> UUID:
    if name not in ids:
        raise Invalid(f'There is no {what} "{name}" that this team may use.')
    return ids[name]


class Applications(Part[ApplicationItem]):
    name = "applications"
    needs = Permission.APPLICATION_KEYS_MANAGE

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, ApplicationItem]]:
        people = {one.id: one.email for one in await member_rows.list_members(visit.connection, visit.team_id)}
        agents = {agent.id for agent in await agent_rows.list_agents(visit.connection, look_as(visit))}
        texts = {one.id: one for one in await kept_rows.list_applications(visit.connection, visit.team_id)}
        return {
            one.name: (
                one.id,
                ApplicationItem(
                    name=one.name,
                    description=one.description,
                    owner=people.get(one.owner_id) if one.owner_id else None,
                    is_disabled=one.is_disabled,
                    is_limited=one.is_limited,
                    data_level=one.data_level,
                    networks=one.networks,
                    keeps_texts=texts[one.id].keeps_texts,
                    text_readers=texts[one.id].text_readers,
                ),
            )
            for one in await application_rows.list_applications(visit.connection, visit.team_id)
            if one.id not in agents  # an agent has an application of the same name, and is made on its own page
        }

    async def add(self, visit: Visit, item: ApplicationItem) -> None:
        owner = await self._find_owner(visit, item)
        made = await applications.create_application(visit, item.name, item.description, owner)
        await self.change(visit, made, item)

    async def change(self, visit: Visit, item_id: UUID, item: ApplicationItem) -> None:
        await applications.change_application(
            visit,
            item_id,
            item.description,
            await self._find_owner(visit, item),
            is_disabled=item.is_disabled,
            is_limited=item.is_limited,
            data_level=item.data_level,
        )
        await applications.set_networks(visit, item_id, item.networks)
        await kept.set_application(visit, item_id, keeps_texts=item.keeps_texts, text_readers=item.text_readers)

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        raise Invalid("Applications are never removed, because costs are found by their name. Switch it off instead.")

    async def _find_owner(self, visit: Visit, item: ApplicationItem) -> UUID | None:
        if item.owner is None:
            return None
        people = {one.email: one.id for one in await member_rows.list_members(visit.connection, visit.team_id)}
        return find_id(people, item.owner, "person")


class GuardrailGroups(Part[GroupItem]):
    name = "guardrail_groups"
    needs = Permission.GUARDRAILS_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, GroupItem]]:
        names = {model_id: name for name, model_id in (await find_models(visit)).items()}
        return {
            group.name: (
                group.id,
                GroupItem(
                    name=group.name,
                    description=group.description,
                    checks=[
                        CheckItem(
                            **check.model_dump(exclude={"model_id"}),
                            # A model that was taken away has no name here any more. Its id at least says which it was.
                            model=names.get(check.model_id, str(check.model_id)) if check.model_id else None,
                        )
                        for check in group.checks or []
                    ],
                ),
            )
            for group in await guardrail_rows.list_groups(visit.connection, visit.team_id)
            if group.owner is None
        }

    async def add(self, visit: Visit, item: GroupItem) -> None:
        await guardrails.create_group(visit, await self._read_wish(visit, item))

    async def change(self, visit: Visit, item_id: UUID, item: GroupItem) -> None:
        await guardrails.change_group(visit, item_id, await self._read_wish(visit, item))

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await guardrails.remove_group(visit, item_id)

    async def _read_wish(self, visit: Visit, item: GroupItem) -> NewGroup:
        models = await find_models(visit)
        checks = []
        for check in item.checks:
            model_id = find_id(models, check.model, "model") if check.model else None
            try:
                checks.append(GuardrailCheck(**check.model_dump(exclude={"model"}), model_id=model_id))
            except ValidationError as error:
                raise Invalid(error.errors()[0]["msg"].removeprefix("Value error, ")) from error
        return NewGroup(item.name, item.description, checks)


class Policies(Part[PolicyItem]):
    name = "policies"
    needs = Permission.GUARDRAILS_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, PolicyItem]]:
        return {
            policy.name: (
                policy.id,
                PolicyItem(
                    group=policy.group_name,
                    **{name: getattr(policy, name) for name in PolicyItem.model_fields if name != "group"},
                ),
            )
            for policy in await guardrail_rows.list_policies(visit.connection, visit.team_id)
        }

    async def add(self, visit: Visit, item: PolicyItem) -> None:
        await guardrails.create_policy(visit, await self._read_wish(visit, item))

    async def change(self, visit: Visit, item_id: UUID, item: PolicyItem) -> None:
        await guardrails.change_policy(visit, item_id, await self._read_wish(visit, item))

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await guardrails.remove_policy(visit, item_id)

    async def _read_wish(self, visit: Visit, item: PolicyItem) -> NewPolicy:
        groups = {group.name: group.id for group in await guardrail_rows.list_groups(visit.connection, visit.team_id)}
        fields: dict[str, Any] = {name: getattr(item, name) for name in PolicyItem.model_fields if name != "group"}
        return NewPolicy(group_id=find_id(groups, item.group, "group of checks"), **fields)


class Limits(Part[LimitItem]):
    name = "limits"
    needs = Permission.BUDGETS_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, LimitItem]]:
        found = await limit_rows.list_limits(visit.connection, visit.team_id, with_use=False)
        return {limit.name: (limit.id, pick(LimitItem, limit)) for limit in found}

    async def add(self, visit: Visit, item: LimitItem) -> None:
        await limits.create_limit(visit, item.as_wish())

    async def change(self, visit: Visit, item_id: UUID, item: LimitItem) -> None:
        await limits.change_limit(visit, item_id, item.as_wish())

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await limits.remove_limit(visit, item_id)


class ToolRules(Part[ToolRuleItem]):
    name = "tool_rules"
    needs = Permission.GUARDRAILS_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, ToolRuleItem]]:
        found = await tool_rule_rows.list_rules(visit.connection, visit.team_id)
        return {rule.name: (rule.id, pick(ToolRuleItem, rule)) for rule in found}

    async def add(self, visit: Visit, item: ToolRuleItem) -> None:
        await tool_rules.create_rule(visit, item.as_wish())

    async def change(self, visit: Visit, item_id: UUID, item: ToolRuleItem) -> None:
        await tool_rules.change_rule(visit, item_id, item.as_wish())

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await tool_rules.remove_rule(visit, item_id)


class Routes(Part[RouteItem]):
    name = "routes"
    needs = Permission.ROUTES_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, RouteItem]]:
        return {
            route.name: (
                route.id,
                RouteItem(
                    name=route.name,
                    strategy=route.strategy,
                    keeps_model_s=route.keeps_model_s,
                    slow_after_ms=route.slow_after_ms,
                    is_personal=route.is_personal,
                    targets=[TargetItem(model=one.model, weight=one.weight, rules=one.rules) for one in route.targets],
                    shadow=ShadowItem(model=route.shadow.model, percent=route.shadow.percent) if route.shadow else None,
                ),
            )
            for route in await route_rows.list_routes(visit.connection, look_as(visit))
            if not route.is_shared and route.owner is None
        }

    async def add(self, visit: Visit, item: RouteItem) -> None:
        await routes.create_route(visit, visit.team_id, await self._read_wish(visit, item))

    async def change(self, visit: Visit, item_id: UUID, item: RouteItem) -> None:
        await routes.change_route(visit, visit.team_id, item_id, await self._read_wish(visit, item))

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await routes.remove_route(visit, visit.team_id, item_id)

    async def _read_wish(self, visit: Visit, item: RouteItem) -> NewRoute:
        if not item.targets:
            raise Invalid("A virtual model needs at least one model.")
        models = await find_models(visit)
        targets = [NewTarget(find_id(models, one.model, "model"), one.weight, one.rules) for one in item.targets]
        shadow = None
        if item.shadow:
            shadow = NewShadow(find_id(models, item.shadow.model, "model"), item.shadow.percent)
        return NewRoute(
            item.name, item.strategy, item.keeps_model_s, item.slow_after_ms, item.is_personal, targets, shadow
        )


class Skills(Part[SkillItem]):
    """Each name begins with that of the team. In the file it does not, so that it fits another team too."""

    name = "skills"
    needs = Permission.AGENTS_EDIT

    async def read(self, visit: Visit) -> dict[str, tuple[UUID, SkillItem]]:
        team = await team_rows.read_team(visit.connection, visit.team_id)
        found = {}
        for skill in await skill_rows.list_skills(visit.connection, look_as(visit)):
            if skill.is_ours:
                name = skill.name.removeprefix(name_in_company(team.slug, "", is_platform=team.is_platform))
                item = SkillItem(name=name, description=skill.description, content=skill.content, enabled=skill.enabled)
                found[name] = (skill.id, item)
        return found

    async def add(self, visit: Visit, item: SkillItem) -> None:
        made = await skills.add_skill(visit, item.name, self._read_wish(item))
        if not item.enabled:
            await skills.change_skill(visit, made, self._read_wish(item))

    async def change(self, visit: Visit, item_id: UUID, item: SkillItem) -> None:
        await skills.change_skill(visit, item_id, self._read_wish(item))

    async def remove(self, visit: Visit, item_id: UUID) -> None:
        await skills.remove_skill(visit, item_id)

    def _read_wish(self, item: SkillItem) -> SkillWish:
        return SkillWish(item.description, item.content, item.enabled)


async def find_models(visit: Visit) -> dict[str, UUID]:
    return {model.name: model.id for model in await route_rows.list_models(visit.connection, look_as(visit))}


# In this order: a policy names a group, so the group must be there first.
PARTS: tuple[Part[Any], ...] = (
    Applications(),
    GuardrailGroups(),
    Policies(),
    Limits(),
    ToolRules(),
    Routes(),
    Skills(),
)
