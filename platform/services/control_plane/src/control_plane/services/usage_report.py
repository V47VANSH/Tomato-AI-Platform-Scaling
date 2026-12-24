"""The report on usage, spend, waiting times and errors, from two databases."""

from datetime import date

from control_plane.database.connection import Database
from control_plane.domain.usage_report import Line, begin_and_end, make_lines
from control_plane.repositories.usage_report import read_spend, read_traffic


async def report_usage(database: Database, first: date, last: date) -> list[Line]:
    """Shows all teams. Whoever calls this must have checked that the reader may see them."""
    begin, end = begin_and_end(first, last)
    async with database.platform.connect() as main:
        spend = await read_spend(main, begin, end)
    async with database.all_traces.connect() as telemetry:
        traffic = await read_traffic(telemetry, begin, end)
    return make_lines(spend, traffic)
