"""The two faces of the control plane.

They are separate apps on separate ports, so an internal address can never be reached through the public one by mistake.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from tomato_common.web import add_metrics_page, create_app

from control_plane.api import (
    access as access_lists,
)
from control_plane.api import (
    accounts,
    agents,
    applications,
    audit_log,
    cache,
    change_requests,
    eval_hook,
    evaluations,
    guardrails,
    health,
    kept,
    key_rules,
    keys,
    knowledge,
    limits,
    me,
    members,
    numbers,
    opinions,
    passes,
    platform_reports,
    platform_shared,
    platform_teams,
    policies,
    prompts,
    provider_accounts,
    refunds,
    reports,
    routes,
    settings_file,
    settings_for_gateways,
    skills,
    teams,
    tool_rules,
    tool_servers,
    tool_sign_ins,
)
from control_plane.api.person_access import PersonAccess, check_every_address_has_a_rule
from control_plane.api.problems import add_problem_answers
from control_plane.api.service_access import ServiceAccess
from control_plane.api.team_access import TeamRules
from control_plane.database.connection import Database, is_database_ready
from control_plane.domain.passes import PassKeys
from control_plane.services.accounts import Accounts
from control_plane.services.agent_runs import AgentRuns
from control_plane.services.alerts import AlertChannels
from control_plane.services.catalog import read_known_tool_servers
from control_plane.services.eval_teams import EvalTeams
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.services.health import HealthCheck
from control_plane.services.login import Login
from control_plane.services.provider_accounts import ProviderAccounts
from control_plane.services.tool_rules import WaitingCalls
from control_plane.services.tool_servers import ToolServers
from control_plane.services.tool_sign_ins import ToolSignIns


@dataclass(frozen=True)
class Console:
    """What the console's API works with."""

    database: Database
    login: Login
    accounts: Accounts
    provider_accounts: ProviderAccounts
    tool_servers: ToolServers
    tool_sign_ins: ToolSignIns
    pass_keys: PassKeys
    agent_runs: AgentRuns
    alert_channels: AlertChannels
    health: HealthCheck


def create_public_app(console: Console) -> FastAPI:
    """The console's API. Every address under /api names who may use it, or this fails."""
    app = create_app("Tomato control plane")
    app.middleware("http")(forbid_copies)
    add_problem_answers(app)
    access = PersonAccess(console.database, console.login)
    rules = TeamRules(access)
    for router in (
        me.create_router(access, console.accounts),
        accounts.create_router(access, console.accounts),
        teams.create_router(rules),
        members.create_router(rules, access),
        applications.create_router(rules),
        access_lists.create_router(rules),
        keys.create_router(rules),
        key_rules.create_router(rules, access),
        passes.create_router(rules, console.pass_keys),
        policies.create_router(rules),
        guardrails.create_router(rules),
        limits.create_router(rules, console.alert_channels),
        routes.create_router(rules),
        change_requests.create_router(rules, access),
        audit_log.create_router(rules, access),
        reports.create_router(rules, access),
        numbers.create_router(rules, access),
        opinions.create_router(rules),
        kept.create_router(rules),
        cache.create_router(rules),
        platform_teams.create_router(access),
        platform_shared.create_router(access),
        health.create_router(access, console.health),
        provider_accounts.create_router(rules, access, console.provider_accounts),
        tool_servers.create_router(rules, access, console.tool_servers, read_known_tool_servers()),
        tool_sign_ins.create_router(rules, console.tool_sign_ins),
        tool_rules.create_router(rules),
        knowledge.create_router(rules),
        agents.create_router(rules, console.agent_runs),
        skills.create_router(rules),
        prompts.create_router(rules),
        evaluations.create_router(rules),
        refunds.create_router(rules, access),
        settings_file.create_router(rules),
    ):
        app.include_router(router)
    check_every_address_has_a_rule(app)
    return app


async def forbid_copies(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Every answer depends on who is asking, and one of them holds a new key. No program in between may keep any."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def create_internal_app(
    database: Database,
    access: ServiceAccess,
    settings: GatewaySettings,
    eval_teams: EvalTeams | None = None,
    sign_ins: ToolSignIns | None = None,
    pass_keys: PassKeys | None = None,
) -> FastAPI:
    """For our own services and monitoring only. Without eval_teams, the address of the test hook does not exist."""
    app = create_app("Tomato control plane, internal")
    add_problem_answers(app)
    add_metrics_page(app)

    # "Ready" is not "healthy". Without its database this service is healthy, since a restart would not help, but it is
    # not ready, so nobody should send it work.
    async def say_ready() -> JSONResponse:
        if await is_database_ready(database):
            return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "not ready"}, status_code=503)

    app.add_api_route("/ready", say_ready, methods=["GET"])
    app.include_router(settings_for_gateways.create_router(settings, access))
    app.include_router(tool_rules.create_internal_router(WaitingCalls(database.platform), access))
    app.include_router(platform_reports.create_internal_router(database, access))
    if sign_ins is not None:
        app.include_router(tool_sign_ins.create_internal_router(sign_ins, access))
    if pass_keys is not None:
        app.include_router(agents.create_internal_router(pass_keys, access))
        app.include_router(evaluations.create_internal_router(pass_keys, access, database.platform))
    if eval_teams is not None:
        app.include_router(eval_hook.create_router(eval_teams, access))
    return app
