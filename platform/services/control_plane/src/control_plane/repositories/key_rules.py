"""What the company asks of new keys, in all teams."""

from typing import Annotated

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class KeyRules(BaseModel):
    application_days: Annotated[int, Field(ge=1, le=3650)] | None  # the longest life. None: keys need no end
    own_days: Annotated[int, Field(ge=1, le=90)]  # the same for the keys of people
    needs_owner: bool  # somebody has to answer for an application before it gets a key


READ = "SELECT application_days, own_days, needs_owner FROM control.key_rules"
LOCK = f"{READ} FOR UPDATE"
CHANGE = """
UPDATE control.key_rules SET application_days = :application_days, own_days = :own_days, needs_owner = :needs_owner
"""


async def read_rules(connection: AsyncConnection, *, is_for_a_change: bool = False) -> KeyRules:
    return KeyRules(**(await connection.execute(text(LOCK if is_for_a_change else READ))).mappings().one())


async def change_rules(connection: AsyncConnection, rules: KeyRules) -> None:
    await connection.execute(text(CHANGE), rules.model_dump())
