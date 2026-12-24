"""The settings that every gateway keeps in memory (docs/decisions/0031-one-settings-version-v1.md)."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid5

from pydantic_core import to_json
from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.repositories.snapshot import read_snapshot, read_version


@dataclass(frozen=True)
class Snapshot:
    version: UUID
    document: bytes  # JSON, as contracts/settings.v1.schema.json describes it


class GatewaySettings:
    """Prepares the snapshot once after each change, however many gateways ask for it."""

    def __init__(self, engine: AsyncEngine, pass_keys: Sequence[dict[str, str]] = ()) -> None:
        """pass_keys: what gateways need to check a pass. Without any, they accept none."""
        self._pass_keys = pass_keys
        # REPEATABLE READ: every query of a transaction sees the same moment. Otherwise a key could be in the snapshot
        # whose team, made a moment later, is not.
        self._engine = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
        self._newest: Snapshot | None = None
        self._one_at_a_time = asyncio.Lock()

    async def read_version(self) -> UUID:
        async with self._engine.connect() as connection:
            return self._add_pass_keys(await read_version(connection))

    def _add_pass_keys(self, version: UUID) -> UUID:
        """The database does not know these keys. But when we start with another one, gateways need new settings."""
        return uuid5(version, ",".join(key["id"] for key in self._pass_keys))

    async def get_newest(self) -> Snapshot:
        """Return the settings as they are now, or newer."""
        async with self._one_at_a_time:
            if self._newest is None or self._newest.version != await self.read_version():
                self._newest = await self._prepare()
            return self._newest

    async def _prepare(self) -> Snapshot:
        async with self._engine.connect() as connection:
            content = await read_snapshot(connection)
        version = content["version"]
        assert isinstance(version, UUID)  # noqa: S101  tells the type checker what the query returns
        version = self._add_pass_keys(version)
        return Snapshot(version, to_json({**content, "version": version, "pass_keys": self._pass_keys}))
