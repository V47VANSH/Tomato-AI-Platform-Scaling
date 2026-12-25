"""The page that shows how the parts of the platform are."""

from .console import PLATFORM, ConsoleForTests
from .teams import Team


def test_who_is_away_is_an_answer(console: ConsoleForTests, team_a: Team) -> None:
    olga = console.add_person("olga", PLATFORM, "Viewer")
    status, health = console.ask(olga, "GET", "/api/platform/health")
    assert status == 200
    found = {part["name"]: (part["is_well"], part["answered_ms"] is None) for part in health["parts"]}
    assert found == {"well": (True, False), "unwell": (False, False), "gone": (False, True)}
    for database in ("settings_database", "traces_database"):
        assert health[database]["is_well"], database
        assert health[database]["size_bytes"] > 1_000_000, database
    assert health["redis"] == {
        "is_well": True,
        "used_bytes": 1000,
        "most_bytes": 4000,
        "usage_waiting": 0,
        "records_refused": 2,
    }
    # Not for the teams.
    asha = console.add_person("asha", team_a.id, "Admin")
    assert console.ask(asha, "GET", "/api/platform/health")[0] == 404
