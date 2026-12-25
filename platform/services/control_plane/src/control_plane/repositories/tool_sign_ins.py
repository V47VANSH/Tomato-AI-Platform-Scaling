"""How people have signed in at tool servers with their own accounts. All of it is sealed: only a gateway opens it."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

READ_SERVER = """
SELECT name, url, control.read_sign_in_client(id) AS client FROM control.tool_servers
WHERE id = :server_id AND sign_in = 'person' AND enabled
"""

# Whoever does not come back within ten minutes begins again.
FORGET_OLD = "DELETE FROM control.tool_sign_ins_begun WHERE begun_at < now() - interval '10 minutes'"
BEGIN = """
INSERT INTO control.tool_sign_ins_begun (state, server_id, person_id, ciphertext)
VALUES (:state, :server_id, :person_id, :ciphertext)
"""
# Reading it takes it away, so that nobody can come back twice.
COME_BACK = """
DELETE FROM control.tool_sign_ins_begun WHERE state = :state AND begun_at > now() - interval '10 minutes'
RETURNING server_id, ciphertext
"""
KEEP = """
INSERT INTO control.tool_sign_ins (server_id, person_id, ciphertext, ends_at)
VALUES (:server_id, :person_id, :ciphertext, :ends_at)
ON CONFLICT (server_id, person_id)
DO UPDATE SET ciphertext = excluded.ciphertext, ends_at = excluded.ends_at, signed_in_at = now()
"""
FORGET = "DELETE FROM control.tool_sign_ins WHERE server_id = :server_id AND person_id = :person_id RETURNING server_id"
READ = "SELECT ciphertext FROM control.tool_sign_ins WHERE server_id = :server_id AND person_id = :person_id"

# FOR UPDATE: two calls at the same moment must not renew it twice. Many servers accept that only once.
LOCK = """
SELECT servers.url, ins.ciphertext, ins.ends_at, ins.ends_at < now() + interval '2 minutes' AS must_be_renewed
FROM control.tool_sign_ins AS ins JOIN control.tool_servers AS servers ON servers.id = ins.server_id
WHERE ins.server_id = :server_id AND ins.person_id = :person_id FOR UPDATE OF ins
"""
RENEW = """
UPDATE control.tool_sign_ins SET ciphertext = :ciphertext, ends_at = :ends_at
WHERE server_id = :server_id AND person_id = :person_id
"""


@dataclass(frozen=True)
class SignInServer:
    name: str
    url: str
    client: str | None  # who we are there. None: nobody typed that in


@dataclass(frozen=True)
class Kept:
    url: str
    ciphertext: str
    ends_at: datetime | None
    must_be_renewed: bool | None  # None: nobody knows when it ends


async def read_server(connection: AsyncConnection, server_id: UUID) -> SignInServer | None:
    """None: this team knows no such server, or nobody signs in there."""
    row = (await connection.execute(text(READ_SERVER), {"server_id": server_id})).mappings().one_or_none()
    return None if row is None else SignInServer(**row)


async def begin(connection: AsyncConnection, state: str, server_id: UUID, person_id: UUID, ciphertext: str) -> None:
    await connection.execute(text(FORGET_OLD))
    values = {"state": state, "server_id": server_id, "person_id": person_id, "ciphertext": ciphertext}
    await connection.execute(text(BEGIN), values)


async def come_back(connection: AsyncConnection, state: str) -> tuple[UUID, str] | None:
    """The server, and what the gateway needs to go on. None: this person did not begin that, or too long ago."""
    row = (await connection.execute(text(COME_BACK), {"state": state})).one_or_none()
    return None if row is None else (row.server_id, row.ciphertext)


async def keep(
    connection: AsyncConnection, server_id: UUID, person_id: UUID, ciphertext: str, ends_at: datetime | None
) -> None:
    values = {"server_id": server_id, "person_id": person_id, "ciphertext": ciphertext, "ends_at": ends_at}
    await connection.execute(text(KEEP), values)


async def forget(connection: AsyncConnection, server_id: UUID, person_id: UUID) -> bool:
    """False: there was none."""
    row = await connection.execute(text(FORGET), {"server_id": server_id, "person_id": person_id})
    return row.one_or_none() is not None


async def read(connection: AsyncConnection, server_id: UUID, person_id: UUID) -> str | None:
    values = {"server_id": server_id, "person_id": person_id}
    ciphertext: str | None = (await connection.execute(text(READ), values)).scalar_one_or_none()
    return ciphertext


async def lock(connection: AsyncConnection, server_id: UUID, person_id: UUID) -> Kept | None:
    values = {"server_id": server_id, "person_id": person_id}
    row = (await connection.execute(text(LOCK), values)).mappings().one_or_none()
    return None if row is None else Kept(**row)


async def renew(
    connection: AsyncConnection, server_id: UUID, person_id: UUID, ciphertext: str, ends_at: datetime | None
) -> None:
    values = {"server_id": server_id, "person_id": person_id, "ciphertext": ciphertext, "ends_at": ends_at}
    await connection.execute(text(RENEW), values)
