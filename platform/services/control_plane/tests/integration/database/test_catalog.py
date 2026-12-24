"""Filling a new installation, and leaving alone what an admin has changed."""

import asyncio

import pytest
from control_plane.database.migrate import migrate_forwards
from control_plane.domain.catalog import Catalog
from control_plane.services.catalog import add_missing, read_real_catalog, read_test_catalog
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from .throwaway_server import PASSWORD, Database, create_database


@pytest.fixture(scope="module")
def database(server_port: int) -> Database:
    database = create_database(server_port, "catalog")
    migrate_forwards(database.migrator_address())
    return database


def fill(database: Database, catalog: Catalog) -> list[str]:
    async def fill_once() -> list[str]:
        address = URL.create(
            "postgresql+asyncpg", "control_platform", PASSWORD, "127.0.0.1", database.port, database.name
        )
        engine = create_async_engine(address)
        try:
            async with engine.begin() as connection:
                return await add_missing(connection, catalog)
        finally:
            await engine.dispose()

    return asyncio.run(fill_once())


def test_a_custom_model_with_the_name_of_a_provider(server_port: int) -> None:
    """The models of the catalog must not be asked for at somebody's own server."""
    database = create_database(server_port, "catalog_and_custom")
    migrate_forwards(database.migrator_address())
    with database.transaction("control_platform") as platform:
        platform.execute(
            """INSERT INTO control.users (id, email, display_name)
               VALUES ('01900000-0000-7000-8000-000000000001', 'asha@tomato.example', 'Asha')"""
        )
        platform.execute(
            """INSERT INTO control.providers (name, kind, base_url, is_custom, prepared_by)
               VALUES ('groq', 'openai_format', 'https://own.example', true, '01900000-0000-7000-8000-000000000001')"""
        )
    added = fill(database, read_real_catalog())
    assert "gemini" in added
    with database.transaction("control_platform") as platform:
        rows = platform.execute(
            "SELECT count(models.id) FROM control.providers LEFT JOIN control.models ON provider_id = providers.id"
            " WHERE providers.name = 'groq'"
        ).fetchall()
    assert rows == [(0,)]


def test_everything_is_added_once_and_recorded(database: Database) -> None:
    catalog = read_real_catalog()
    models = [model for provider in catalog.providers for model in provider.models]

    first, second = fill(database, catalog), fill(database, catalog)

    names = [p.name for p in catalog.providers] + [m.name for m in models] + [f"route {r.name}" for r in catalog.routes]
    assert sorted(first) == sorted(names)
    assert second == []
    with database.transaction("control_platform") as platform:
        groq = platform.execute(
            """SELECT base_url, credential_env, is_test, upstream_name, supports_tools, supports_json_schema,
                      context_window, input_micro_inr_per_mtok, output_micro_inr_per_mtok, usd_inr_rate::text,
                      source_url
               FROM control.providers
               JOIN control.models ON provider_id = providers.id
               JOIN control.model_prices ON model_id = models.id
               WHERE providers.name = 'groq'"""
        ).fetchall()
        targets = platform.execute(
            """SELECT alias FROM control.route_targets
               JOIN control.routes ON routes.id = route_id
               JOIN control.models ON models.id = model_id
               WHERE routes.name = 'default' ORDER BY position"""
        ).fetchall()
        entries = platform.execute(
            "SELECT action, count(*) FROM audit.audit_log WHERE actor_id = 'catalog' GROUP BY action"
        ).fetchall()
        written = platform.execute(
            "SELECT DISTINCT written_by, actor_kind, team_id, after ->> 'name' IS NULL FROM audit.audit_log"
            " WHERE action = 'provider.created'"
        ).fetchall()
    assert groq == [
        (
            *("https://api.groq.com/openai/v1", "GROQ_API_KEY", False, "openai/gpt-oss-120b", True, True, 131072),
            *(30_480_747, 65_579_789, "92.3659", "https://console.groq.com/docs/model/openai/gpt-oss-120b"),
        )
    ]
    assert [name for (name,) in targets] == [route.models for route in catalog.routes if route.name == "default"][0]
    assert dict(entries) == {
        "provider.created": len(catalog.providers),
        "model.created": len(models),
        "price.created": len(models),
        "route.created": len(catalog.routes),
    }
    assert written == [("control_platform", "service", None, False)]


def test_what_an_admin_changed_stays_and_a_new_model_is_added(database: Database) -> None:
    catalog = read_test_catalog("http://old.example/v1")
    without_the_last_model = catalog.model_copy(
        update={
            "providers": [
                catalog.providers[0].model_copy(update={"models": catalog.providers[0].models[:1]}),
                catalog.providers[1],
            ]
        }
    )
    fill(database, without_the_last_model)
    with database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.providers SET enabled = false WHERE name = 'mock-a'")
        platform.execute("UPDATE control.routes SET strategy = 'fastest' WHERE name = 'test'")

    added = fill(database, read_test_catalog("http://new.example/v1"))

    assert added == [model.name for model in catalog.providers[0].models[1:]]
    with database.transaction("control_platform") as platform:
        assert platform.execute(
            "SELECT base_url, enabled, is_test FROM control.providers WHERE name = 'mock-a'"
        ).fetchall() == [("http://old.example/v1", False, True)]
        assert platform.execute("SELECT strategy FROM control.routes WHERE name = 'test'").fetchall() == [("fastest",)]
        assert platform.execute(
            "SELECT count(*) FROM control.route_targets JOIN control.routes ON routes.id = route_id WHERE name = 'test'"
        ).fetchall() == [(2,)]
