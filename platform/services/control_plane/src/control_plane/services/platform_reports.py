"""Answers the questions of assistants with the same numbers as the console."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from control_plane.domain.platform_reports import (
    FROM_THE_LEDGER,
    Report,
    read_question,
    write_numbers,
    write_overview,
)
from control_plane.domain.problems import NotFound
from control_plane.domain.usage_report import INDIA
from control_plane.repositories.people import PLATFORM_TEAM
from control_plane.repositories.reports import read_names
from control_plane.repositories.teams import read_team
from control_plane.services.numbers import show_numbers
from control_plane.services.reports import show_overview
from control_plane.services.visit import Visit


async def answer(visit: Visit, report: Report, arguments: Mapping[str, Any]) -> str:
    """The caller has checked that the reader may see the numbers of the team, or for the Platform team those of all."""
    question = read_question(arguments)
    window = question.read_window(datetime.now(INDIA).date())
    is_platform = visit.team_id == PLATFORM_TEAM
    teams = await choose_teams(visit, question.team, is_platform=is_platform)
    by = question.by or ("team" if is_platform else "model")
    if by in FROM_THE_LEDGER:
        return write_overview(report, by, window, await show_overview(visit, window, teams))
    assert by not in ("team", "model", "day")  # noqa: S101  for the type checker
    page = await show_numbers(visit, by, window, teams)
    return write_numbers(report, by, window, page.lines)


async def choose_teams(visit: Visit, name: str, *, is_platform: bool) -> dict[UUID, str]:
    if is_platform:
        teams = await read_names(visit.connection, are_test_teams=False)
    else:
        teams = {visit.team_id: (await read_team(visit.connection, visit.team_id)).name}
    if not name:
        return teams
    chosen = {id: team for id, team in teams.items() if team.casefold() == name.casefold()}
    if not chosen:
        raise NotFound(f'There is no team "{name}" whose numbers this key may show.')
    return chosen
