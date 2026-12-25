"""A check that the gateway would not understand must not be saved."""

import pytest
from control_plane.domain.checks import GuardrailCheck
from pydantic import ValidationError

GOOD = [
    {"kind": "secrets", "when_found": "hide"},
    {"kind": "words", "patterns": [r"EMP-\d{4}", r"(?i)basil|(?P<name>x)", r"\p{Devanagari}+", r"\\1", r"\++[+*+]"]},
    {"kind": "links", "values": ["tomato.example"]},
    {"kind": "links"},
    {"kind": "length", "longest": 5},
    {"kind": "personal_data", "values": ["pan"], "when_found": "hide"},
]
BAD = [
    {"kind": "weather"},
    {"kind": "sql", "when_found": "hide"},
    {"kind": "topics"},
    {"kind": "words"},
    {"kind": "length"},
    {"kind": "secrets", "values": ["x"]},
    {"kind": "secrets", "patterns": ["x"]},
    {"kind": "personal_data", "values": ["shoe size"]},
    {"kind": "links", "values": ["https://tomato.example"]},
    {"kind": "labels", "values": ["Region!"]},
    *({"kind": "words", "patterns": [pattern]} for pattern in ("(", "(?=a)", "(?<!a)b", r"(a)\1", "a++", "a{2000}")),
]


@pytest.mark.parametrize("check", GOOD, ids=str)
def test_good_checks(check: dict[str, object]) -> None:
    GuardrailCheck.model_validate(check)


@pytest.mark.parametrize("check", BAD, ids=str)
def test_checks_that_nobody_could_run(check: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        GuardrailCheck.model_validate(check)
