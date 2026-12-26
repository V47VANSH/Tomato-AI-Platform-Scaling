"""Every permission there is (docs/decisions/0015-roles-and-permissions-v2.md).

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
    ACCESS_MANAGE = "access.manage"  # who may use what the team has (docs/decisions/0041)
    ACCOUNTS_PREPARE = "accounts.prepare"  # accounts at providers. Somebody else approves them (docs/decisions/0042)
    ACCOUNTS_MANAGE = "accounts.manage"  # also those that are approved: their key, on and off
    TOOLS_PREPARE = "tools.prepare"  # the same two for servers with tools (docs/decisions/0053)
    TOOLS_MANAGE = "tools.manage"

    # Across all teams
    PLATFORM_SETTINGS_READ = "platform.settings.read"
    PLATFORM_USAGE_READ = "platform.usage.read"  # never the text of a message
    PLATFORM_ROUTES_PREPARE = "platform.routes.prepare"
    PLATFORM_BUDGET_CAPS_APPROVE = "platform.budget_caps.approve"
    PLATFORM_TOOLS_APPROVE = "platform.tools.approve"
    PLATFORM_ENDPOINTS_APPROVE = "platform.endpoints.approve"
    PLATFORM_PROVIDERS_MANAGE = "platform.providers.manage"
    PLATFORM_PRICES_MANAGE = "platform.prices.manage"
    PLATFORM_GUARDRAILS_MANAGE = "platform.guardrails.manage"  # policies that other teams cannot take away
    PLATFORM_TEAMS_MANAGE = "platform.teams.manage"
    PLATFORM_BUDGET_CAPS_MANAGE = "platform.budget_caps.manage"
    PLATFORM_PEOPLE_MANAGE = "platform.people.manage"
    PLATFORM_TEAM_ADMINS_ASSIGN = "platform.team_admins.assign"

    @property
    def is_platform(self) -> bool:
        return self.startswith(PLATFORM)

    @property
    def meaning(self) -> str:
        return MEANINGS[self]


# What the console shows beside each box when somebody makes a role.
MEANINGS = {
    Permission.USAGE_READ: "See usage, cost and traces, without the text of messages",
    Permission.TOOLS_USE: "Use the tools given to the role",
    Permission.KNOWLEDGE_USE: "Use the knowledge given to the role",
    Permission.REPORT_KEYS_CREATE: "Make a personal key for spend reports, read only",
    Permission.DEVELOPMENT_KEYS_CREATE: "Make a personal key for development, and use the playground",
    Permission.MESSAGES_READ: "Read the text of messages in traces, without personal data",
    Permission.PROMPTS_EDIT: "Build and test prompts",
    Permission.AGENTS_EDIT: "Build and test agents",
    Permission.KNOWLEDGE_EDIT: "Upload and change knowledge",
    Permission.EVALS_RUN: "Run evaluations",
    Permission.RELEASES_PUBLISH: "Release to production",
    Permission.RELEASES_APPROVE: "Approve releases",
    Permission.TOOL_CALLS_APPROVE: "Approve tool calls",
    Permission.REFUNDS_APPROVE: "Approve customers' refunds",
    Permission.GUARDRAILS_EDIT: "Change guardrails",
    Permission.CACHE_EDIT: "Change the cache",
    Permission.ROUTES_EDIT: "Change virtual models",
    Permission.BUDGETS_EDIT: "Set budgets, up to the cap",
    Permission.MEMBERS_MANAGE: "Add and remove people, and choose their role",
    Permission.APPLICATION_KEYS_MANAGE: "Make applications, switch them off, and manage their keys",
    Permission.ROLES_MANAGE: "Make and change custom roles",
    Permission.ACCESS_MANAGE: "Decide who may use what the team has, and share it with other teams",
    Permission.ACCOUNTS_PREPARE: "Add provider accounts and models, and ask for their approval",
    Permission.ACCOUNTS_MANAGE: "Switch provider accounts and models on and off, and replace keys",
    Permission.TOOLS_PREPARE: "Add MCP servers, choose and describe their tools, and ask for their approval",
    Permission.TOOLS_MANAGE: "Switch MCP servers on and off, replace their keys, and remove them",
    Permission.PLATFORM_SETTINGS_READ: "Read the settings of all teams",
    Permission.PLATFORM_USAGE_READ: "See usage, cost and traces of all teams, never the text of messages",
    Permission.PLATFORM_ROUTES_PREPARE: "Change the virtual models that all teams share",
    Permission.PLATFORM_BUDGET_CAPS_APPROVE: "Approve bigger budget caps",
    Permission.PLATFORM_TOOLS_APPROVE: "Approve new and changed tools",
    Permission.PLATFORM_ENDPOINTS_APPROVE: "Approve provider accounts and their models",
    Permission.PLATFORM_PROVIDERS_MANAGE: "Take back approvals of provider accounts, and say which data may go there",
    Permission.PLATFORM_PRICES_MANAGE: "Change prices",
    Permission.PLATFORM_GUARDRAILS_MANAGE: "Make guardrail policies for other teams, or for all",
    Permission.PLATFORM_TEAMS_MANAGE: "Create, rename and disable teams, and make roles for all teams",
    Permission.PLATFORM_BUDGET_CAPS_MANAGE: "Set budget caps",
    Permission.PLATFORM_PEOPLE_MANAGE: "Create and disable accounts",
    Permission.PLATFORM_TEAM_ADMINS_ASSIGN: "Give a team an admin",
}
