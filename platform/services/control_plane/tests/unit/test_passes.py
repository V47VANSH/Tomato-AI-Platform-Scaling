"""Passes for the playground. The gateway checks the same example of the contract."""

import base64
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from control_plane.domain.passes import LASTS, PassKeys

CONTRACTS = Path(__file__).resolve().parents[5] / "contracts"
EXAMPLE: dict[str, Any] = json.loads((CONTRACTS / "pass.v1.example.json").read_text(encoding="utf-8"))
OTHER = base64.b64encode(b"o" * 32).decode()


def test_the_example_of_the_contract() -> None:
    """This kind of signature is always the same for the same content, so we can compare the whole pass."""
    keys = PassKeys(EXAMPLE["signing_key"])
    issued_at = datetime.fromtimestamp(EXAMPLE["issued_at"], UTC)
    secret = keys.issue(UUID(EXAMPLE["person_id"]), UUID(EXAMPLE["team_id"]), issued_at)
    assert secret.split(".") == EXAMPLE["pass"]
    assert keys.describe() == [EXAMPLE["pass_key"]]
    assert (EXAMPLE["ends_at"] - EXAMPLE["issued_at"], LASTS.total_seconds()) == (300, 300)


def test_the_pass_of_an_agent() -> None:
    keys, issued_at = PassKeys(EXAMPLE["signing_key"]), datetime.fromtimestamp(EXAMPLE["issued_at"], UTC)
    agent, person, team = (UUID(EXAMPLE[name]) for name in ("agent_id", "person_id", "team_id"))
    assert keys.issue_for_agent(agent, issued_at, person, team).split(".") == EXAMPLE["pass_of_the_agent"]
    claims = keys.issue_for_agent(agent, issued_at, None, team).split(".")[1]
    assert set(json.loads(base64.urlsafe_b64decode(claims + "=="))) == {"agent", "iat", "exp"}  # by its timetable


def test_the_pass_for_an_evaluation() -> None:
    keys, issued_at = PassKeys(EXAMPLE["signing_key"]), datetime.fromtimestamp(EXAMPLE["issued_at"], UTC)
    secret = keys.issue_for_evaluation(UUID(EXAMPLE["person_id"]), UUID(EXAMPLE["team_id"]), issued_at)
    assert secret.split(".") == EXAMPLE["pass_for_an_evaluation"]


def test_what_is_in_a_pass() -> None:
    """Nothing about rights, and nothing personal."""
    header, claims, _ = EXAMPLE["pass"]
    assert json.loads(base64.urlsafe_b64decode(header + "==")) == {
        "alg": "EdDSA",
        "typ": "tomato-pass+jwt",
        "kid": EXAMPLE["pass_key"]["id"],
    }
    assert json.loads(base64.urlsafe_b64decode(claims + "==")) == {
        "sub": EXAMPLE["person_id"],
        "team": EXAMPLE["team_id"],
        "iat": EXAMPLE["issued_at"],
        "exp": EXAMPLE["ends_at"],
    }


def test_while_a_key_is_replaced_the_first_one_signs() -> None:
    keys = PassKeys(f"{EXAMPLE['signing_key']}, {OTHER}")
    issued_at = datetime.fromtimestamp(EXAMPLE["issued_at"], UTC)
    secret = keys.issue(UUID(EXAMPLE["person_id"]), UUID(EXAMPLE["team_id"]), issued_at)
    assert secret.split(".") == EXAMPLE["pass"]
    assert keys.describe() == [EXAMPLE["pass_key"], *PassKeys(OTHER).describe()]


def test_gateways_learn_nothing_that_signs() -> None:
    [described] = PassKeys(OTHER).describe()
    assert base64.b64decode(described["public_key"]) != b"o" * 32
    assert OTHER not in str(described)


def test_without_a_key_nobody_gets_a_pass() -> None:
    keys = PassKeys("")
    assert (keys.can_sign, keys.describe()) == (False, [])
    assert PassKeys(OTHER).can_sign


@pytest.mark.parametrize("text", ["short", base64.b64encode(b"x" * 31).decode(), f"{OTHER},", ","])
def test_a_wrong_key(text: str) -> None:
    with pytest.raises(ValueError, match=r"32 bytes|not base64"):
        PassKeys(text)
