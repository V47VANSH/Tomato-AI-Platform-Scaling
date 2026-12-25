"""Create teams and keys and see who used what, until the console can do it.

    docker compose exec control-plane python -m control_plane.operate create-team support "Customer support"
    docker compose exec control-plane python -m control_plane.operate create-key support --application support-chat
    docker compose exec control-plane python -m control_plane.operate revoke-key support tmt_Zk3v
    docker compose exec control-plane python -m control_plane.operate report --from 2026-12-01
    docker compose exec control-plane python -m control_plane.operate prepare-support

The new key is printed once and cannot be shown again.
"""

import argparse
import asyncio
import sys
from datetime import date, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.database.connection import connect
from control_plane.domain.usage_report import INDIA, as_table
from control_plane.repositories.audit import Actor
from control_plane.repositories.roles import find_shared_role
from control_plane.repositories.teams import find_team
from control_plane.services.applications import find_or_make
from control_plane.services.keys import KeyWish, create_key, revoke_by_prefix
from control_plane.services.teams import create_team
from control_plane.services.usage_report import report_usage
from control_plane.settings import Settings
from control_plane.support_chat.prepare import Demo, prepare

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

    today = datetime.now(INDIA).date()
    report = commands.add_parser("report", help="usage, spend, waiting times and errors of all teams")
    report.add_argument("--from", dest="first", type=date.fromisoformat, default=today, help="a day. Default: today")
    report.add_argument("--to", dest="last", type=date.fromisoformat, default=today, help="this day counts too")

    support = commands.add_parser("prepare-support", help="the team, the rules and the agent of the support chat")
    support.add_argument("--team", default="customer-support", help="its short name")
    support.add_argument("--model", default="auto", help="a model or a route for the agent")
    return parser.parse_args(arguments)


async def run(wish: argparse.Namespace) -> str:
    """Do one thing in one transaction. A LookupError says why it could not be done."""
    settings = Settings()
    database = connect(settings)
    try:
        if wish.command == "report":
            return as_table(await report_usage(database, wish.first, wish.last))
        if wish.command == "prepare-support":
            if not settings.agent_runtime_token.get_secret_value():
                raise LookupError("TOMATO_AGENT_RUNTIME_TOKEN is empty, and without it no agent answers")
            secret = settings.support_key.get_secret_value()
            return await prepare(database, Demo(wish.team, wish.model, secret, settings.first_admin_email))
        async with database.platform.begin() as connection:
            if wish.command == "create-team":
                return await add_team(connection, wish)
            team_id = await find_team(connection, wish.slug)
            if team_id is None:
                raise LookupError(f"There is no team {wish.slug}")
            if wish.command == "create-key":
                role_id = await find_shared_role(connection, "Viewer")  # asking models needs only the use "models"
                application = await find_or_make(connection, ACTOR, team_id, wish.application)
                key_wish = KeyWish(application.name, wish.environment, role_id, application_id=application.id)
                _, key = await create_key(connection, ACTOR, team_id, key_wish)
                return key.secret
            if not await revoke_by_prefix(connection, ACTOR, team_id, wish.prefix):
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
