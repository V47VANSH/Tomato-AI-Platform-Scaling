"""Data sets, and what has to be true before a comparison costs money (docs/decisions/0066)."""

import json
from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from control_plane.domain.problems import Invalid
from control_plane.domain.prompts import PromptVariable, VariableName

MOST_ITEMS = 500  # in one data set
MOST_VERSIONS = 4  # of prompts in one comparison
MOST_MODELS = 4
MOST_ANSWERS = 2000  # of one comparison
MOST_OPEN_RUNS = 3  # of one team, waiting or running

# How an answer is compared with the expected one. "exact": the same text. "json_fields": the same values in the
# expected fields. "judge": a model says whether the answer does what is expected of it.
Scorer = Literal["exact", "json_fields", "judge"]


class NewDatasetItem(BaseModel):
    variables: Annotated[
        dict[VariableName, Annotated[str, StringConstraints(max_length=20_000)]], Field(max_length=100)
    ] = {}
    message: Annotated[str, StringConstraints(max_length=20_000)] = ""  # what the user says after the prompt
    expected: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    scorer: Scorer = "exact"


def check_items(items: Sequence[NewDatasetItem]) -> None:
    for number, item in enumerate(items, start=1):
        if item.scorer == "json_fields" and not is_filled_object(item.expected):
            raise Invalid(
                f'Question {number}: for "fields" the expected answer is a JSON object, like {{"refund": true}}.'
            )


def is_filled_object(text: str) -> bool:
    try:
        value = json.loads(text)
    except ValueError:
        return False
    return isinstance(value, dict) and value != {}


def check_variables(name: str, variables: Sequence[PromptVariable], items: Sequence[NewDatasetItem]) -> None:
    """name: of the version, for people. The gateway would refuse it too, but only after others have cost money."""
    needed = {variable.name for variable in variables if variable.usual is None}
    for number, item in enumerate(items, start=1):
        if missing := sorted(needed - item.variables.keys()):
            raise Invalid(f'{name} needs the variable "{missing[0]}", and question {number} does not have it.')


def check_amount(items: int, variants: int) -> None:
    if items == 0:
        raise Invalid("This data set has no question yet.")
    if items * variants > MOST_ANSWERS:
        raise Invalid(f"This would be {items * variants:,} answers. One comparison has at most {MOST_ANSWERS:,}.")
