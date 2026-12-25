"""Start the control plane:  python -m control_plane"""

import asyncio
import os

import httpx2
import uvicorn
from fastapi import FastAPI
from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets

from control_plane.api.service_access import ServiceAccess
from control_plane.apps import Console, create_internal_app, create_public_app
from control_plane.clients.channels import connect_channels
from control_plane.clients.login_service import LoginService, connect_login_service
from control_plane.clients.names import look_up
from control_plane.clients.tool_gateway import ToolGateway, connect_tool_gateway
from control_plane.database.connection import Database, connect
from control_plane.domain.eval_team import EvalLimits
from control_plane.domain.passes import PassKeys
from control_plane.domain.sealing import read_key
from control_plane.repositories.alerts_in_redis import AlertsInRedis
from control_plane.repositories.settings_in_redis import SettingsInRedis, connect_redis
from control_plane.services.accounts import Accounts
from control_plane.services.agent_runs import AgentRuns
from control_plane.services.alerts import AlertChannels, Alerting
from control_plane.services.announcer import Announcer
from control_plane.services.audit_watch import AuditWatch
from control_plane.services.catalog import read_known_providers
from control_plane.services.eval_teams import EvalTeams
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.services.health import HealthCheck
from control_plane.services.kept import Forgetting
from control_plane.services.login import Login
from control_plane.services.outside import Outside
from control_plane.services.provider_accounts import ProviderAccounts
from control_plane.services.tool_servers import ToolServers
from control_plane.services.tool_sign_ins import ToolSignIns
from control_plane.settings import Settings, read_parts


def main() -> None:
    # Logs come first, so that a mistake in the settings is reported cleanly as well.
    redactor = Redactor(find_secrets(os.environ))
    configure_logs("control-plane", "INFO", redactor)

    settings = Settings()
    configure_logs("control-plane", settings.log_level, redactor)
    asyncio.run(serve(settings))


async def serve(settings: Settings) -> None:
    """Run both apps in one process until it is told to stop, and four small tasks beside them."""
    database = connect(settings)
    redis = connect_redis(settings.redis_url.get_secret_value())
    pass_keys = PassKeys(settings.pass_signing_key.get_secret_value())
    gateway_settings = GatewaySettings(database.snapshot, pass_keys.describe())
    sealed_copy = SettingsInRedis(redis, read_key(settings.encryption_key.get_secret_value()))
    tokens = {"gateway": settings.gateway_token.get_secret_value()}
    if agent_runtime_token := settings.agent_runtime_token.get_secret_value():
        tokens["agent_runtime"] = agent_runtime_token  # an empty one would let everybody in
    if eval_runner_token := settings.eval_runner_token.get_secret_value():
        tokens["eval_runner"] = eval_runner_token
    access = ServiceAccess(tokens)
    login_connection = connect_login_service(settings.login_address)
    channels = connect_channels(look_up, allows_private=settings.allow_private_urls)
    alert_channels = AlertChannels(read_key(settings.encryption_key.get_secret_value()), channels)
    tool_gateway = connect_tool_gateway(settings.tool_gateway_address)
    tools = ToolGateway(tool_gateway, settings.gateway_token.get_secret_value())
    parts_connection = httpx2.AsyncClient(trust_env=False)
    health = HealthCheck(parts_connection, redis, database.platform, database.all_traces, read_parts(settings.parts))
    console = create_console(settings, database, login_connection, pass_keys, alert_channels, tools, health)
    public = create_server(create_public_app(console), settings.host, settings.port)
    internal = create_server(
        create_internal_app(
            database,
            access,
            gateway_settings,
            create_eval_teams(settings, database),
            console.tool_sign_ins,
            pass_keys,
        ),
        settings.host,
        settings.internal_port,
    )
    announcing = asyncio.create_task(Announcer(gateway_settings, sealed_copy).run())
    watching = asyncio.create_task(AuditWatch(database.platform).run())
    alerting = asyncio.create_task(Alerting(AlertsInRedis(redis), database.platform, alert_channels).run())
    forgetting = asyncio.create_task(Forgetting(database.platform, database.all_traces).run())
    try:
        await asyncio.gather(public.serve(), internal.serve())
    finally:
        announcing.cancel()
        watching.cancel()
        alerting.cancel()
        forgetting.cancel()
        await channels.close()
        await parts_connection.aclose()
        await tool_gateway.aclose()
        await login_connection.aclose()
        await redis.aclose()
        await database.close()


def create_console(
    settings: Settings,
    database: Database,
    http: httpx2.AsyncClient,
    pass_keys: PassKeys,
    alert_channels: AlertChannels,
    tool_gateway: ToolGateway,
    health: HealthCheck,
) -> Console:
    """Without the address of a login service nobody can sign in. The rest of the control plane works all the same."""
    outside = Outside(
        read_key(settings.encryption_key.get_secret_value()), look_up, allows_private=settings.allow_private_urls
    )
    service = LoginService(http, settings.login_secret_key.get_secret_value()) if settings.login_address else None
    return Console(
        database=database,
        login=Login(service, issuer=f"{settings.login_address}/auth/v1"),
        accounts=Accounts(database, service, settings.first_admin_email),
        provider_accounts=ProviderAccounts(outside, read_known_providers()),
        tool_servers=ToolServers(outside, tool_gateway),
        tool_sign_ins=ToolSignIns(tool_gateway, settings.console_address.rstrip("/"), database.platform),
        pass_keys=pass_keys,
        agent_runs=AgentRuns(settings.agent_runtime_token.get_secret_value()),
        alert_channels=alert_channels,
        health=health,
    )


def create_eval_teams(settings: Settings, database: Database) -> EvalTeams | None:
    """Return None if the hook is switched off."""
    if not settings.eval_hooks:
        return None
    limits = EvalLimits(
        per_minute=settings.eval_teams_per_minute,
        per_day=settings.eval_teams_per_day,
        per_day_in_total=settings.eval_teams_per_day_in_total,
        default_rpm=settings.eval_default_rpm,
        default_budget_inr=settings.eval_default_budget_inr,
    )
    return EvalTeams(database.platform, limits, settings.eval_route)


def create_server(app: FastAPI, host: str, port: int) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,  # keep our own log format
        access_log=False,  # it would print whole addresses; our own line for each request does not
        server_header=False,
    )
    return uvicorn.Server(config)


if __name__ == "__main__":
    main()
