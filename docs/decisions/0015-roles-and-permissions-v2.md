# 0015. Four roles, the same in every team, and custom roles when needed

- **Version:** 2
- **Status:** Accepted

## Context

Forty teams of employees share one console. Customers never use it and have no role ([0027](0027-customers-and-employees-v2.md)). A team must not see another team's keys, spend or prompts. The aim is to keep it simple: four default roles that are the same in every team, one role per person per team, and custom roles that can be made in the
console. This replaces two earlier drafts, one of them with eight roles.

## Decision

**A role is a named set of permissions: what somebody may do.** What they may do it *with*, such as a model, a tool or a document, is in the access list of that thing ([0041](0041-one-way-to-give-access-v2.md)), which can name a role. The four default names are easy to change.

| May do in the team | Viewer | Developer | Manager | Admin |
|---|:-:|:-:|:-:|:-:|
| See usage, cost and traces without message text | yes | yes | yes | yes |
| Use the tools and knowledge given to them | yes | yes | yes | yes |
| See what they may use, and ask for more | yes | yes | yes | yes |
| Build and test prompts, agents, knowledge and evals | | yes | yes | yes |
| Make a personal key for spend reports, read only | yes | yes | yes | yes |
| Make a personal key for development | | yes | yes | yes |
| Read redacted message text in traces | | yes | yes | yes |
| Release to production | | | yes | yes |
| Approve releases, tool calls and customers' refunds | | | yes | yes |
| Change guardrails, cache and routes | | | yes | yes |
| Manage members, applications, their keys and custom roles | | | | yes |
| Decide who may use what the team has, and share it with other teams | | | | yes |
| Set budgets, up to the cap the Platform team gave | | | yes | yes |

**Custom roles.** A team admin can make one for the team, and a platform admin can make one for all teams. Nobody can put a permission into
a role that they do not hold themselves.

**The Platform team.** Someone must run providers and create teams. That is the built-in Platform team, with the same four roles:

| Role in the Platform team | Adds, across all teams |
|---|---|
| Viewer | Read settings, spend and traces without message text. For evaluators, finance and auditors |
| Developer | Prepare shared routes, models and MCP servers |
| Manager | Approve budget caps, new or changed tools, and custom endpoints |
| Admin | Providers, prices, teams, caps, people, and assigning an admin to a team |

- These extra permissions exist only in the Platform team. A role in any other team can never contain them.
- Running the platform does not include reading a team's messages or approving its refunds. That needs a role in that team.
- The Platform team cannot be deleted, and neither it nor any other team can lose its last admin.

**Internal requests need a second person.** An employee cannot approve their own request to raise a budget cap, enable a tool that changes
something, or run such a tool through an agent they are using. This holds for every role. For releases, it is on by default and a team admin can turn
it off. A customer's refund is different: the customer asks, and one Manager or Admin decides.

**Enforcement.**

- One function answers "may this identity do this in this team?", and one more "with this thing?" ([0041](0041-one-way-to-give-access-v2.md)). Anything not allowed is refused.
- Every address of the console's API names the right it needs. If one names none, the service does not start.
- Another team's record returns 404, so its existence is not revealed.
- Every table that belongs to a team also uses Postgres row-level security, so a forgotten filter returns nothing. With no team set, nothing is returned.
- Each service has its own database user, limited to its schemas. None can skip those rules.
- The Platform team's view across teams uses a separate user that has no right to message text or documents. Users and rules: [database](../database-v3.md#keeping-teams-apart).

How a role is found and checked quickly is [0025](0025-fast-access-checks-v1.md).

## Alternatives considered

- **Eight roles in two places.** Separates finance, security and audit more strictly. Harder to explain and run; a client who needs it can make those as custom roles.
- **A fifth, global administrator role.** Clear, but a second kind of role to explain. The Platform team reaches the same result with one idea.
- **Roles inside the login token.** Saves a lookup, but a removed person keeps access until the token expires.
- **A policy engine such as OPA or OpenFGA.** Powerful for complex sharing rules. Ours fit in a few tables.

## Consequences

- Internal requests need two employee accounts, also in a demo. Customer refunds need one.
- A platform admin can give themselves a role in any team. This cannot be prevented, so it is logged and the team's admins are told.
- Finance and auditors share the platform Viewer role unless a custom role is made.
- A test checks every role against every action, custom roles included.
- Another test reads the list of tables from the database and fails if a team's table has no row rule, or if a service user could skip the rules.
