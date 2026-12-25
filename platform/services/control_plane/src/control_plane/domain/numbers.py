"""Who used what, and what it cost: the numbers of a team, sorted in one of several ways."""

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

By = Literal["model", "route", "tool", "application", "agent", "person", "team"]


class NumberLine(BaseModel):
    name: str | None  # None: no model answered, nobody in particular asked, or this reader may not know them
    requests: int  # questions to models. Sorted by tools: their calls
    tool_calls: int
    refused: int  # by us, or because the question was wrong
    failed: int
    input_tokens: int
    output_tokens: int
    cost_micro_inr: int
    average_ms: float
    last_at: datetime


class NumbersPage(BaseModel):
    begin: datetime
    lines: list[NumberLine]  # the most expensive first, and then those with the most requests


# A program for tables would work these out as formulas. Somebody could write one into the name of an application.
BEGINS_A_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def write_csv(columns: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    """A table for Excel and others. Texts that could be formulas get a ' in front."""
    file = io.StringIO()
    writer = csv.writer(file, lineterminator="\r\n")
    writer.writerow(columns)
    writer.writerows([as_cell(value) for value in row] for row in rows)
    return file.getvalue()


def as_cell(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str) and value.startswith(BEGINS_A_FORMULA):
        return f"'{value}"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else value
