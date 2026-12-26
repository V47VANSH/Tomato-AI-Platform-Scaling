"""A console to test with: our real API and database, and the pretend login service. Nothing needs a network."""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from typing import Any, cast

import httpx2
from control_plane.apps import Console, create_public_app
from control_plane.clients.channels import Channels
from control_plane.clients.login_service import LoginService
from control_plane.database.connection import Database as Connections
from control_plane.database.connection import connect
from control_plane.domain.addresses import NetworkAddress
from control_plane.domain.passes import PassKeys
from control_plane.domain.sealing import read_key
from control_plane.domain.tools import FoundTool, Look, SignInStep
from control_plane.repositories.snapshot import KEYS
from control_plane.repositories.tool_servers import SealedKeys
from control_plane.services.accounts import Accounts
from control_plane.services.agent_runs import AgentRuns
from control_plane.services.alerts import AlertChannels, Alerting
from control_plane.services.catalog import read_known_providers
from control_plane.services.health import HealthCheck
from control_plane.services.login import Login
from control_plane.services.outside import Outside
from control_plane.services.provider_accounts import ProviderAccounts
from control_plane.services.tool_rules import WaitingCalls
from control_plane.services.tool_servers import ToolServers
from control_plane.services.tool_sign_ins import ToolSignIns
from control_plane.settings import Settings
from fastapi.testclient import TestClient
from mock_login.accounts import Account
from mock_login.app import create_mock_login
from mock_login.settings import Settings as LoginSettings
from redis.asyncio import Redis

from .throwaway_server import Database

PLATFORM = uuid.UUID("00000000-0000-7000-8000-000000000001")
AGENT_RUNTIME_TOKEN = "pretend-agent-runtime"
LOGIN_ADDRESS = "http://login.example"
FIRST_ADMIN = "first.admin@tomato.example"
VISITOR = "visitor@tomato.example"  # an account that anybody can use from the sign-in page
SAME_MOMENT = "Somebody else has changed something here at the same moment"

# Where names lead, so that no test needs the internet.
NAMES = {
    "models.example": ["2606:4700::6812:7c0", "104.18.7.192"],
    "api.openai.com": ["104.18.7.192"],
    "other.example": ["104.18.7.193"],
    "inside.example": ["10.0.0.5"],
    "both.example": ["104.18.7.192", "10.0.0.5"],
}


async def look_up(host: str, port: int) -> list[NetworkAddress]:
    del port
    return [ip_address(text) for text in NAMES.get(host, [])]


@dataclass
class Person:
    """Somebody who is signed in."""

    id: uuid.UUID
    email: str
    headers: dict[str, str]


class ConsoleForTests:
    def __init__(self, client: TestClient, login: TestClient, database: Database) -> None:
        self.client = client
        self.login = login  # the pretend login service
        self.database = database
        self.chat_rooms: list[httpx2.Request] = []  # what was sent to the channels of alerts
        self.line = PretendLine()
        self.alerting: Alerting | None = None
        self.tool_gateway = PretendToolGateway()
        self.sign_ins: ToolSignIns | None = None
        self.waiting_calls: WaitingCalls | None = None

    def add_person(self, name: str = "asha", team: uuid.UUID | None = None, role: str | uuid.UUID = "Viewer") -> Person:
        """Somebody with an account in both places. role: a default one by its name, or a custom one by its id."""
        email = f"{name}-{uuid.uuid4().hex[:8]}@tomato.example"
        person = self.sign_in_directly(email)
        with self.database.transaction("control_platform") as platform:
            platform.execute("INSERT INTO control.users VALUES (%s, %s, %s)", [person.id, email, name.title()])
        if team is not None:
            self.add_member(team, person, role)
        return person

    def add_member(self, team: uuid.UUID, person: Person, role: str | uuid.UUID) -> None:
        role_id = self.find_role(team, role) if isinstance(role, str) else role
        with self.database.transaction("control_platform") as platform:
            platform.execute("INSERT INTO control.team_members VALUES (%s, %s, %s)", [team, person.id, role_id])

    def make_role(self, team: uuid.UUID, *permissions: str) -> uuid.UUID:
        """A custom role with exactly these rights."""
        with self.database.transaction("control_app", team) as app:
            row = app.execute(
                "INSERT INTO control.roles (team_id, name) VALUES (%s, %s) RETURNING id", [team, uuid.uuid4().hex]
            ).fetchone()
            assert row is not None
            for permission in permissions:
                app.execute("INSERT INTO control.role_permissions VALUES (%s, %s, %s)", [row[0], team, permission])
        role: uuid.UUID = row[0]
        return role

    def ask(
        self, person: Person, method: str, address: str, body: object = None, *, is_too_late: bool = False
    ) -> tuple[int, Any]:
        """The status, and what the answer says. is_too_late: somebody else was quicker by a moment."""
        answer = self.client.request(method, address, json=body, headers=person.headers)
        # The database refuses with the same status as our own checks, but cannot say what to do. If anybody else hears
        # its sentence, one of our checks is gone.
        assert (SAME_MOMENT in answer.text) == is_too_late, answer.text
        if answer.headers.get("Content-Type", "").startswith("text/csv"):
            return answer.status_code, answer.text
        return answer.status_code, answer.json() if answer.content else None

    def find_role(self, team: uuid.UUID, name: str) -> uuid.UUID:
        """A default role as this team would give it."""
        with self.database.transaction("control_platform") as platform:
            row = platform.execute(
                "SELECT id FROM control.roles WHERE is_default AND name = %s AND team_id IS NOT DISTINCT FROM %s",
                [name, team if team == PLATFORM else None],
            ).fetchone()
        assert row is not None
        role: uuid.UUID = row[0]
        return role

    def sign_in_directly(self, email: str) -> Person:
        """Without a password, because most tests are not about that."""
        account: Account = self.login.app.state.accounts.add(email, uuid.uuid4().hex)  # type: ignore[attr-defined]
        token = self.login.app.state.tokens.make(account)  # type: ignore[attr-defined]
        return Person(account.id, email, {"Authorization": f"Bearer {token}"})

    def sign_in(self, email: str, password: str) -> httpx2.Response:
        """As the console does it."""
        return self.login.post(
            "/auth/v1/token?grant_type=password",
            json={"email": email, "password": password},
            headers={"apikey": "pretend-publishable"},
        )

    def sign_in_with(self, email: str, password: str) -> Person:
        answer = self.sign_in(email, password)
        assert answer.status_code == 200, answer.text
        session = answer.json()
        headers = {"Authorization": f"Bearer {session['access_token']}"}
        return Person(uuid.UUID(session["user"]["id"]), email, headers)

    def handle_alerts(self, *alerts: dict[str, object]) -> None:
        """As if the gateways had put these into Redis."""
        assert self.alerting is not None
        assert self.client.portal is not None
        self.line.entries = [
            (str(number), {name: value if isinstance(value, str) else json.dumps(value) for name, value in one.items()})
            for number, one in enumerate(alerts)
        ]
        self.client.portal.call(self.alerting.look)

    def gateway_keys(self) -> set[str]:
        """The ids of all keys that the gateways accept at this moment."""
        with self.database.transaction("control_snapshot") as snapshot:
            return {str(row[0]) for row in snapshot.execute(KEYS.encode()).fetchall()}

    def read_changes(self, team: uuid.UUID | None, kind: str) -> list[tuple[str, Any, Any]]:
        """Action, before and after, of one kind of change in the audit log, the oldest first."""
        with self.database.transaction("control_platform") as platform:
            rows = platform.execute(
                """SELECT action, before, after FROM audit.audit_log
                   WHERE team_id IS NOT DISTINCT FROM %s AND action LIKE %s ORDER BY id""",
                [team, f"{kind}.%"],
            ).fetchall()
        return [(str(row[0]), row[1], row[2]) for row in rows]

    def read_log(self, team: uuid.UUID | None) -> list[tuple[str, str]]:
        """Who did what, from the audit log of one team, or of the platform."""
        with self.database.transaction("control_platform") as platform:
            rows = platform.execute(
                "SELECT actor_id, action FROM audit.audit_log WHERE team_id IS NOT DISTINCT FROM %s ORDER BY id", [team]
            ).fetchall()
        return [(str(row[0]), str(row[1])) for row in rows]


class PretendLine:
    """The line of alerts, without Redis."""

    def __init__(self) -> None:
        self.entries: list[tuple[str, dict[str, str]]] = []

    async def read(self) -> list[tuple[str, dict[str, str]]]:
        return self.entries

    async def remove(self, ids: list[str]) -> None:
        self.entries = [entry for entry in self.entries if entry[0] not in ids]


class PretendToolGateway:
    """What a tool server says when we look at it."""

    def __init__(self) -> None:
        self.answer = Look(problem="", tools=[])
        self.asked: list[tuple[str, SealedKeys]] = []
        self.renewed = 0
        self.is_over = False  # the other side does not renew any more

    def say(self, *tools: dict[str, Any], problem: str = "") -> None:
        schema = {"type": "object", "properties": {"id": {"type": "string"}}}
        usual = {"description": "Invented", "input_schema": schema, "effect": "read"}
        self.answer = Look(problem=problem, tools=[FoundTool.model_validate(usual | tool) for tool in tools])

    async def look(self, url: str, keys: SealedKeys, sign_in: str | None = None) -> Look:
        self.asked.append((url, keys))
        return self.answer

    # Signing in: the "sealed" texts here are plain, so that a test can see whose they are.

    async def begin_sign_in(self, url: str, state: str, client: str | None, console: str) -> SignInStep:
        return SignInStep(address=f"https://sign-in.example/?state={state}", sealed="begun")

    async def finish_sign_in(self, url: str, begun: str, code: str, issuer: str) -> SignInStep:
        if code == "wrong":
            return SignInStep(problem="Signing in there did not work.")
        ends_at = datetime.now(UTC) + (timedelta(minutes=1) if code == "short" else timedelta(hours=1))
        return SignInStep(sealed=f"token for {code}", ends_at=ends_at)

    async def renew_sign_in(self, url: str, sealed: str) -> SignInStep:
        self.renewed += 1
        if self.is_over:
            return SignInStep(problem="It is over.", is_over=True)
        return SignInStep(sealed="renewed", ends_at=datetime.now(UTC) + timedelta(hours=1))


class PretendRedis:
    async def info(self, _: str) -> dict[str, int]:
        return {"used_memory": 1000, "maxmemory": 4000}

    async def xlen(self, line: str) -> int:
        return 2 if line.endswith("refused") else 0


def create_health_check(connections: Connections) -> HealthCheck:
    """One part that is ready, one that is not, and one that does not answer."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "gone":
            raise httpx2.ConnectError("nobody is there")
        return httpx2.Response(200 if request.url.host == "well" else 503)

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    parts = {name: f"http://{name}/ready" for name in ("well", "unwell", "gone")}
    redis = cast(Redis, PretendRedis())
    return HealthCheck(http, redis, connections.platform, connections.all_traces, parts)


@contextmanager
def run_console(database: Database, settings: Settings, *, sign_up_open: bool = False) -> Iterator[ConsoleForTests]:
    mock_login = create_mock_login(LoginSettings(SUPABASE_URL=LOGIN_ADDRESS, sign_up_open=sign_up_open))
    http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=mock_login), base_url=LOGIN_ADDRESS)
    service = LoginService(http, "pretend-secret")
    connections = connect(settings)
    sent: list[httpx2.Request] = []

    def receive(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(500 if "broken" in request.url.path else 200)

    rooms = Channels(
        httpx2.AsyncClient(transport=httpx2.MockTransport(receive)),
        look_up,
        allows_private=settings.allow_private_urls,
    )
    sealing_key = read_key(settings.encryption_key.get_secret_value())
    channels = AlertChannels([sealing_key], rooms)
    outside = Outside(sealing_key, look_up, allows_private=settings.allow_private_urls)
    tool_gateway = PretendToolGateway()
    sign_ins = ToolSignIns(tool_gateway, "https://console.example", connections.platform)
    console = Console(
        database=connections,
        login=Login(service, issuer=f"{LOGIN_ADDRESS}/auth/v1"),
        accounts=Accounts(connections, service, FIRST_ADMIN, [VISITOR]),
        provider_accounts=ProviderAccounts(outside, read_known_providers()),
        tool_servers=ToolServers(outside, tool_gateway),
        tool_sign_ins=sign_ins,
        pass_keys=PassKeys(settings.pass_signing_key.get_secret_value()),
        alert_channels=channels,
        agent_runs=AgentRuns(AGENT_RUNTIME_TOKEN),
        health=create_health_check(connections),
    )
    # "with" keeps one event loop for all requests. Connections to the database belong to the loop that opened them.
    with TestClient(create_public_app(console), raise_server_exceptions=False) as client:
        tests = ConsoleForTests(client, TestClient(mock_login), database)
        tests.chat_rooms = sent
        tests.tool_gateway = tool_gateway
        tests.sign_ins = sign_ins
        tests.waiting_calls = WaitingCalls(connections.platform)
        tests.alerting = Alerting(tests.line, connections.platform, channels)
        yield tests
        assert client.portal is not None
        client.portal.call(connections.close)
