"""Models for the tests of routes and of the settings file. All tests share them, because models cannot be deleted."""

from .teams import insert
from .throwaway_server import Database

MODELS = ("rt-first", "rt-second", "rt-off", "rt-pretend")


def create_models(database: Database) -> dict[str, str]:
    """Two that work, one that is switched off, and one of a test provider."""
    ids = {}
    with database.transaction("control_platform") as platform:
        providers = {
            is_test: insert(
                platform,
                """INSERT INTO control.providers (name, kind, base_url, is_test)
                   VALUES (%s, 'openai_format', 'https://x.example', %s) RETURNING id""",
                f"rt-{is_test}".lower(),
                is_test,
            )
            for is_test in (False, True)
        }
        for name in MODELS:
            ids[name] = insert(
                platform,
                """INSERT INTO control.models (provider_id, alias, upstream_name, context_window, enabled)
                   VALUES (%s, %s, %s, 1000, %s) RETURNING id""",
                *(providers[name == "rt-pretend"], name, name, name != "rt-off"),
            )
            for price, since in ((1, "2026-01-01"), (2, "2026-02-01"), (3, "2126-01-01")):
                platform.execute(
                    "INSERT INTO control.model_prices VALUES (default, %s, %s, 9, 90, 'https://price.example', %s)",
                    [ids[name], price, since],
                )
        platform.execute(
            """INSERT INTO control.routes (name, strategy) VALUES ('default', 'fastest'), ('spare', 'cheapest')
               ON CONFLICT DO NOTHING"""
        )
        test_route = insert(
            platform, "INSERT INTO control.routes (name, strategy) VALUES ('rt-test', 'cheapest') RETURNING id"
        )
        platform.execute(
            "INSERT INTO control.route_targets VALUES (%s, NULL, %s, 1, 1)", [test_route, ids["rt-pretend"]]
        )
    return {name: str(model) for name, model in ids.items()}
