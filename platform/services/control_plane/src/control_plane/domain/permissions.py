"""Every permission there is (docs/decisions/0015-roles-and-permissions-v1.md).

Which role has which of them is in the database, because custom roles can be made while we run. A test compares the
names here with the names there.
"""

from enum import StrEnum

PLATFORM = "platform."  # such a permission exists only in the Platform team. The database checks this too


class Permission(StrEnum):
    # In a team
    USAGE_READ = "usage.read"  # usage, cost, and traces without their text
    TOOLS_USE = "tools.use"
    KNOWLEDGE_USE = "knowledge.use"
    REPORT_KEYS_CREATE = "report_keys.create"
    DEVELOPMENT_KEYS_CREATE = "development_keys.create"
    MESSAGES_READ = "messages.read"  # the text of a trace, without personal data
    PROMPTS_EDIT = "prompts.edit"
    AGENTS_EDIT = "agents.edit"
    KNOWLEDGE_EDIT = "knowledge.edit"
    EVALS_RUN = "evals.run"
    RELEASES_PUBLISH = "releases.publish"
    RELEASES_APPROVE = "releases.approve"
    TOOL_CALLS_APPROVE = "tool_calls.approve"
    REFUNDS_APPROVE = "refunds.approve"
    GUARDRAILS_EDIT = "guardrails.edit"
    CACHE_EDIT = "cache.edit"
    ROUTES_EDIT = "routes.edit"
    BUDGETS_EDIT = "budgets.edit"  # up to the cap
    MEMBERS_MANAGE = "members.manage"
    APPLICATION_KEYS_MANAGE = "application_keys.manage"
    ROLES_MANAGE = "roles.manage"
    ROLE_ACCESS_MANAGE = "role_access.manage"  # which tools and knowledge each role gets

    # Across all teams
    PLATFORM_SETTINGS_READ = "platform.settings.read"
    PLATFORM_USAGE_READ = "platform.usage.read"  # never the text of a message
    PLATFORM_ROUTES_PREPARE = "platform.routes.prepare"
    PLATFORM_MODELS_PREPARE = "platform.models.prepare"
    PLATFORM_MCP_SERVERS_PREPARE = "platform.mcp_servers.prepare"
    PLATFORM_BUDGET_CAPS_APPROVE = "platform.budget_caps.approve"
    PLATFORM_TOOLS_APPROVE = "platform.tools.approve"
    PLATFORM_ENDPOINTS_APPROVE = "platform.endpoints.approve"
    PLATFORM_PROVIDERS_MANAGE = "platform.providers.manage"
    PLATFORM_PRICES_MANAGE = "platform.prices.manage"
    PLATFORM_TEAMS_MANAGE = "platform.teams.manage"
    PLATFORM_BUDGET_CAPS_MANAGE = "platform.budget_caps.manage"
    PLATFORM_PEOPLE_MANAGE = "platform.people.manage"
    PLATFORM_TEAM_ADMINS_ASSIGN = "platform.team_admins.assign"

    @property
    def is_platform(self) -> bool:
        return self.startswith(PLATFORM)
