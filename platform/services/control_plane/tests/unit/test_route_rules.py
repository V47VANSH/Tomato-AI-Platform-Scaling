"""What a person may write into the rules of a route."""

import re
from pathlib import Path
from typing import Any

import pytest
from control_plane.domain.route_rules import LABEL_NAME, Rules
from pydantic import ValidationError

REPOSITORY = Path(__file__).parents[5]


@pytest.mark.parametrize(
    "rules",
    [
        {"headers": {"Authorization": "Bearer x"}},
        {"headers": {"X-API-Key": "x"}},
        {"headers": {"Content-Type": "text/html"}},
        {"headers": {"X-Tomato-Session": "x"}},
        {"headers": {"X-Region": "south\r\nHost: other"}},
        {"settings": {"model": "another"}},
        {"settings": {"messages": []}},
        {"settings": {"stream": False}},
        {"settings": {"max_completion_tokens": 5}},
        {"settings": {"max_tokens": 0}},
        {"settings": {"max_tokens": True}},
        {"settings": {"temperature": "hot"}},
        {"settings": {"note": "x" * 4001}},
        {"tries": 0},
        {"tries": 6},
        {"go_on_after": [500]},  # the next model is asked anyway
        {"only_for": [{"about": "label", "values": ["south"]}]},  # which label?
        {"only_for": [{"about": "application", "label": "region", "values": ["south"]}]},
        {"only_for": [{"about": "person", "values": ["asha"]}]},
        {"only_for": [{"about": "application", "values": []}]},
        {"unknown": 1},
    ],
)
def test_what_is_refused(rules: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Rules.model_validate(rules)


def test_only_what_was_chosen_is_stored() -> None:
    assert Rules().to_store() is None
    assert Rules.model_validate({"tries": None, "headers": {}, "is_never_stand_in": False}).to_store() is None
    chosen = {"tries": 1, "only_for": [{"about": "application", "values": ["support"]}], "settings": {"seed": 7}}
    assert Rules.model_validate(chosen).to_store() == chosen


def test_the_gateway_knows_the_same_labels() -> None:
    """A condition about a label that no request may have would never hold."""
    gateway = (REPOSITORY / "gateway/internal/api/labels.go").read_text(encoding="utf-8")
    pattern = re.search(r"labelName\s*= regexp.MustCompile\(`(.+)`\)", gateway)
    assert pattern is not None
    assert pattern[1] == LABEL_NAME
