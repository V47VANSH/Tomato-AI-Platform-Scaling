"""Create teams and keys by hand, until the console can do it.

    docker compose exec control-plane python -m control_plane.operate create-team support "Customer support"
    docker compose exec control-plane python -m control_plane.operate create-key support --application support-chat
    docker compose exec control-plane python -m control_plane.operate revoke-key support tmt_Zk3v

The new key is printed once and cannot be shown again.
"""

import argparse
import asyncio
import sys

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.database.connection import connect
from control_plane.repositories.audit import Actor
from control_plane.repositories.teams import find_team
from control_plane.services.teams import KeyWish, create_application_key, create_team, revoke_key
from control_plane.settings import Settings

ACTOR = Actor("service", "operator command")


def main(arguments: list[str]) -> int:
    wish = read_arguments(arguments)
    try:
        print(asyncio.run(run(wish)))
    except LookupError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    return 0


def read_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m control_plane.operate")
    commands = parser.add_subparsers(dest="command", required=True)

    team = commands.add_parser("create-team")
    team.add_argument("slug", help="short name for addresses, such as customer-support")
    team.add_argument("name")

    key = commands.add_parser("create-key")
    key.add_argument("slug")
    key.add_argument("--application", required=True)
    key.add_argument("--environment", default="development", choices=["development", "staging", "production"])

    revoke = commands.add_parser("revoke-key")
    revoke.add_argument("slug")
    revoke.add_argument("prefix", help="the first eight characters of the key")
    return parser.parse_args(arguments)


async def run(wish: argparse.Namespace) -> str:
    """Do one thing in one transaction. A LookupError says why it could not be done."""
    database = connect(Settings())
    try:
        async with database.platform.begin() as connection:
            if wish.command == "create-team":
                return await add_team(connection, wish)
            team_id = await find_team(connection, wish.slug)
            if team_id is None:
                raise LookupError(f"There is no team {wish.slug}")
            if wish.command == "create-key":
                key = await create_application_key(
                    connection, ACTOR, team_id, KeyWish(wish.application, wish.environment)
                )
                return key.secret
            if not await revoke_key(connection, ACTOR, team_id, wish.prefix):
                raise LookupError(f"{wish.slug} has no working key that begins with {wish.prefix}")
            return "revoked"
    finally:
        await database.close()


async def add_team(connection: AsyncConnection, wish: argparse.Namespace) -> str:
    try:
        return str(await create_team(connection, ACTOR, wish.slug, wish.name))
    except IntegrityError as error:
        raise LookupError(f"The name {wish.slug} is taken, or is not lower-case letters, digits and hyphens") from error


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
