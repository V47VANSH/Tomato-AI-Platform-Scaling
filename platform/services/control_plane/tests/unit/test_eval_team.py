"""What the test hook accepts, and when it says "enough"."""

import base64
from decimal import Decimal

import pytest
from control_plane.__main__ import create_eval_teams
from control_plane.api.eval_hook import describe
from control_plane.database.connection import connect
from control_plane.domain.eval_team import EvalLimits, EvalTeamWish, TooManyTeams, Uses, check_uses, find_network
from control_plane.settings import Settings
from pydantic import ValidationError

LIMITS = EvalLimits(per_minute=2, per_day=5, per_day_in_total=9, default_rpm=600, default_budget_inr=100)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("{}", (None, None, None)),
        ('{"rpm": null, "budget_inr": null, "blocked_topics": null}', (None, None, None)),
        ('{"rpm": 1, "budget_inr": 0, "blocked_topics": []}', (1, Decimal(0), [])),
        ('{"rpm": 1000000, "budget_inr": 0.000001}', (1_000_000, Decimal("0.000001"), None)),
        ('{"budget_inr": 1000000000, "something_new": true}', (None, Decimal(1_000_000_000), None)),
        ('{"blocked_topics": [" politics ", "a.*b", "x"]}', (None, None, ["politics", "a.*b", "x"])),
    ],
)
def test_what_is_accepted(body: str, expected: tuple[int | None, Decimal | None, list[str] | None]) -> None:
    wish = EvalTeamWish.model_validate_json(body)

    assert (wish.rpm, wish.budget_inr, wish.blocked_topics) == expected


def test_the_most_topics_and_the_longest() -> None:
    topics = ["t" * 100] * 20

    assert EvalTeamWish(blocked_topics=topics).blocked_topics == topics


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ('{"rpm": 0}', "rpm"),
        ('{"rpm": 1000001}', "rpm"),
        ('{"rpm": 1.5}', "rpm"),
        ('{"rpm": "SECRET"}', "rpm"),
        ('{"budget_inr": -0.01}', "budget_inr"),
        ('{"budget_inr": 1000000000.01}', "budget_inr"),
        ('{"budget_inr": "SECRET"}', "budget_inr"),
        ('{"blocked_topics": "SECRET"}', "blocked_topics"),
        ('{"blocked_topics": ["  "]}', "blocked_topics"),
        (f'{{"blocked_topics": ["SECRET{"t" * 95}"]}}', "blocked_topics"),
        (f'{{"blocked_topics": [{", ".join(["1"] * 21)}]}}', "blocked_topics"),
        (f'{{"blocked_topics": [{", ".join(['"t"'] * 21)}]}}', "blocked_topics"),
        ("[]", None),
        ("null", None),
        ("SECRET", None),
    ],
)
def test_what_is_refused_names_the_field_and_repeats_nothing(body: str, field: str | None) -> None:
    with pytest.raises(ValidationError) as error:
        EvalTeamWish.model_validate_json(body)

    answer = describe(error.value)
    assert answer["field"] == field
    assert answer["message"] is not None
    assert answer["message"].startswith(f"{field or 'The body'}: ")
    assert "SECRET" not in answer["message"]


def test_the_last_one_allowed_is_allowed() -> None:
    check_uses(Uses(by_address_last_minute=1, by_address_last_day=4, in_total_last_day=8), LIMITS)


@pytest.mark.parametrize(
    ("uses", "reason", "retry_after"),
    [
        (Uses(2, 2, 2), "Too many test teams in one minute from your address.", 60),
        (Uses(0, 5, 5), "Too many test teams in one day from your address.", 3600),
        (Uses(0, 0, 9), "Too many test teams today.", 3600),
        (Uses(3, 6, 10), "Too many test teams in one minute from your address.", 60),
        # Above a limit: it was lowered, or the hook was used before it existed.
        (Uses(0, 6, 6), "Too many test teams in one day from your address.", 3600),
        (Uses(0, 0, 10), "Too many test teams today.", 3600),
    ],
)
def test_one_more_is_refused(uses: Uses, reason: str, retry_after: int) -> None:
    with pytest.raises(TooManyTeams) as refusal:
        check_uses(uses, LIMITS)
    assert (refusal.value.reason, refusal.value.retry_after_seconds) == (reason, retry_after)


@pytest.mark.parametrize(
    ("address", "network"),
    [("203.0.113.7", "203.0.113.7/32"), ("2001:db8::1", "2001:db8::1/64")],
)
def test_whose_uses_count_together(address: str, network: str) -> None:
    assert find_network(address) == network


@pytest.mark.parametrize("name", ["TOMATO_EVAL_HOOKS", None])
def test_the_hook_exists_only_when_it_is_switched_on(monkeypatch: pytest.MonkeyPatch, name: str | None) -> None:
    for secret in ("CONTROL_APP_DB_PASSWORD", "CONTROL_PLATFORM_DB_PASSWORD", "CONTROL_SNAPSHOT_DB_PASSWORD"):
        monkeypatch.setenv(secret, "only-for-tests")
    monkeypatch.setenv("TOMATO_GATEWAY_TOKEN", "only-for-tests")
    monkeypatch.setenv("TOMATO_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode())
    monkeypatch.delenv("TOMATO_EVAL_HOOKS", raising=False)
    if name is not None:
        monkeypatch.setenv(name, "1")
    settings = Settings()

    assert (create_eval_teams(settings, connect(settings)) is not None) == (name is not None)
    assert (settings.eval_teams_per_minute, settings.eval_teams_per_day) == (60, 300)
    assert (settings.eval_teams_per_day_in_total, settings.eval_default_rpm) == (1000, 600)
    assert (settings.eval_default_budget_inr, settings.eval_route) == (100, "default")
