"""What the company asks of new keys. Keys that exist already stay as they are."""

from control_plane.domain.problems import Conflict, Invalid
from control_plane.repositories import key_rules as rows
from control_plane.repositories.applications import Application
from control_plane.repositories.key_rules import KeyRules
from control_plane.services.visit import Visit


async def change_rules(visit: Visit, wish: KeyRules) -> None:
    before = await rows.read_rules(visit.connection, is_for_a_change=True)
    if wish == before:
        return
    await rows.change_rules(visit.connection, wish)
    await visit.record("key.rules_changed", "key_rules", "company", before=before.model_dump(), after=wish.model_dump())


async def check_key_of_application(visit: Visit, application: Application, days: int | None) -> None:
    rules = await rows.read_rules(visit.connection)
    if rules.needs_owner and application.owner_id is None:
        raise Conflict(f"Somebody has to answer for {application.name} before it gets a key. Choose who.")
    if rules.application_days is not None and (days is None or days > rules.application_days):
        raise Invalid(
            f"In this company a key of an application works for at most {count_days(rules.application_days)}."
        )


async def check_own_key(visit: Visit, days: int) -> None:
    rules = await rows.read_rules(visit.connection)
    if days > rules.own_days:
        raise Invalid(f"In this company a personal key works for at most {count_days(rules.own_days)}.")


def count_days(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"
