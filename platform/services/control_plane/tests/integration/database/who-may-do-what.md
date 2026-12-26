# Who may do what

Every address of the console's API, and which of the default roles may use it. The table is written by hand from [ADR 0015](../../../../../../docs/decisions/0015-roles-and-permissions-v2.md) and not made
from the code. [test_who_may_do_what.py](test_who_may_do_what.py) reads it: it asks every address with every role, and fails if an address is missing here.

"x": may use it. The first four columns are roles in the team that the address names, the last four are roles in the Platform team. An "x" does not say that everything there is allowed: nobody can withdraw the
request of somebody else, or give a right that they do not have. Other tests check that.

## Whoever is signed in

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| GET | `/api/me` | x | x | x | x | x | x | x | x |
| POST | `/api/me/password` | x | x | x | x | x | x | x | x |
| POST | `/api/me/sign-out` | x | x | x | x | x | x | x | x |
| GET | `/api/permissions` | x | x | x | x | x | x | x | x |

## A team: looking

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| GET | `/api/teams/{team_id}` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/members` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/roles` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/key-rules` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/applications` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/keys` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/budgets` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/limits` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/my-limits` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/settings-file/check` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/settings-file` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/alerts` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/alert-channels` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/guardrails` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/guardrail-groups` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/policies` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/models` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/provider-accounts` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/tool-servers` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/known-tool-servers` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/tool-rules` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/tool-calls` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/agents` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/agents/{agent_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/agents/{agent_id}/memories` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/agents/{agent_id}/runs` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/agents/{agent_id}/sessions` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/prompts` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/prompts/{prompt_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/datasets` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/datasets/{dataset_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/evaluations` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/evaluations/{run_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/skills` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/knowledge` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/knowledge-documents` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/knowledge/{base_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions/{version_id}` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/known-providers` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/routes` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/routes/{route_id}/report` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/change-requests` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/audit-log` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/downloads/audit-log` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/audit-log/check` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/overview` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/numbers` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/downloads/numbers` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/downloads/requests` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/guardrail-findings` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/requests` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/requests/{request_id}` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/requests/{request_id}/opinions` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/opinions` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/cache` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/kept` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/settings-file` | x | x | x | x | x | x | x | x |
| GET | `/api/teams/{team_id}/requests/{request_id}/text` | | x | x | x | | | | |
| GET | `/api/teams/{team_id}/past-requests` | | x | x | x | | | | |
| GET | `/api/teams/{team_id}/things` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/things/{thing_id}/access` | x | x | x | x | | | | |
| GET | `/api/teams/{team_id}/unused-access` | | | | x | | | | |
| GET | `/api/teams/{team_id}/other-teams` | | | | x | | | | |

## A team: changing

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| POST | `/api/teams/{team_id}/members` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/members/{person_id}` | | | | x | | | | |
| DELETE | `/api/teams/{team_id}/members/{person_id}` | | | | x | | | | |
| POST | `/api/teams/{team_id}/roles` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/roles/{role_id}` | | | | x | | | | |
| DELETE | `/api/teams/{team_id}/roles/{role_id}` | | | | x | | | | |
| POST | `/api/teams/{team_id}/applications` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/applications/{application_id}` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/applications/{application_id}/networks` | | | | x | | | | |
| POST | `/api/teams/{team_id}/keys/{key_id}/renewals` | | | | x | | | | |
| POST | `/api/teams/{team_id}/keys` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/keys/{key_id}` | | | | x | | | | |
| DELETE | `/api/teams/{team_id}/keys/{key_id}` | | | | x | | | | |
| POST | `/api/teams/{team_id}/own-keys` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/report-keys` | x | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/own-keys/{key_id}` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/passes` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/cache` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/cache/entries` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/budgets/{period}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/budgets/{period}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/limits` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/limits/{limit_id}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/limits/{limit_id}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/alert-channels` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/alert-channels/{channel_id}/test` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/alert-channels/{channel_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/guardrails` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/guardrail-groups` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/guardrail-groups/{group_id}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/guardrail-groups/{group_id}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/policies` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/policies/{policy_id}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/policies/{policy_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/requests/{request_id}/opinion` | x | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/requests/{request_id}/opinion` | x | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/kept` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/kept/applications/{application_id}` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/requests/{request_id}/false-alarms/{policy_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/requests/{request_id}/false-alarms/{policy_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/routes` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/routes/{route_id}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/routes/{route_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/default-route` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/change-requests/bigger-caps` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/change-requests/{request_id}` | x | x | x | x | | | | |

Access lists let everybody of the team in, because somebody can manage one single thing without a right for all of them. Behind the door, everybody else is refused ([test_access.py](test_access.py)).

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| POST | `/api/teams/{team_id}/things/{thing_id}/access` | x | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/things/{thing_id}/access` | x | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/things/{thing_id}/access/{grant_id}` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/provider-accounts` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/provider-accounts/{account_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/provider-accounts/{account_id}/secrets` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/provider-accounts/{account_id}/switch` | | | | x | | | | |
| POST | `/api/teams/{team_id}/provider-accounts/{account_id}/approval` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/provider-accounts/{account_id}/models` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/provider-accounts/{account_id}/known-models` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/provider-accounts/{account_id}/models/{model_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/provider-accounts/{account_id}/models/{model_id}/switch` | | | | x | | | | |
| POST | `/api/teams/{team_id}/tool-servers` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/tool-servers/{server_id}/look` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/tool-servers/{server_id}/sign-in` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/tool-sign-ins` | x | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/tool-servers/{server_id}/sign-in` | x | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}/document` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}/tools/{tool_id}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/tool-servers/{server_id}/approval` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}/secrets` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}/switch` | | | | x | | | | |
| PUT | `/api/teams/{team_id}/tool-servers/{server_id}/result-level` | | | | x | | | | |
| DELETE | `/api/teams/{team_id}/tool-servers/{server_id}` | | | | x | | | | |
| POST | `/api/teams/{team_id}/tool-rules` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-rules/{rule_id}` | | | x | x | | | | |
| DELETE | `/api/teams/{team_id}/tool-rules/{rule_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/tool-calls/{call_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/refunds/{refund_id}` | | | x | x | | | | |
| GET | `/api/teams/{team_id}/refunds` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/agents/{agent_id}/sessions` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}/questions` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}/runs/{run_id}/stop` | x | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/agents/{agent_id}/memories/{memory_id}` | x | x | x | x | | | | |
| POST | `/api/teams/{team_id}/agents` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/agents/{agent_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/agents/{agent_id}/versions` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/agents/{agent_id}/live` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/agents/{agent_id}/schedules` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/agents/{agent_id}/schedules/{schedule_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/agents/{agent_id}/schedules/{schedule_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/datasets` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/datasets/{dataset_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/datasets/{dataset_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/datasets/{dataset_id}/items` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/datasets/{dataset_id}/items/{item_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/evaluations` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/evaluations/{run_id}/stop` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/prompts` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/prompts/{prompt_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/prompts/{prompt_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/prompts/{prompt_id}/versions` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/prompts/{prompt_id}/labels/{label}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/prompts/{prompt_id}/labels/{label}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/prompts/{prompt_id}/releases` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/change-requests/releases/{request_id}` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/release-rule` | | | | x | | | | |
| POST | `/api/teams/{team_id}/skills` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/skills/{skill_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/skills/{skill_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/knowledge` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/knowledge/{base_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/knowledge/{base_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/knowledge/{base_id}/documents` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions` | | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions/{version_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/knowledge/{base_id}/questions` | | x | x | x | | | | |
| DELETE | `/api/teams/{team_id}/knowledge/{base_id}/questions/{question_id}` | | x | x | x | | | | |
| POST | `/api/teams/{team_id}/virtual-servers` | | | x | x | | | | |
| PUT | `/api/teams/{team_id}/virtual-servers/{server_id}` | | | x | x | | | | |
| POST | `/api/teams/{team_id}/change-requests/access` | x | x | x | x | | | | |
| PUT | `/api/teams/{team_id}/change-requests/access/{request_id}` | x | x | x | x | | | | |

## All teams: looking

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| GET | `/api/platform/overview` | | | | | x | x | x | x |
| GET | `/api/platform/numbers` | | | | | x | x | x | x |
| GET | `/api/platform/downloads/numbers` | | | | | x | x | x | x |
| GET | `/api/platform/requests` | | | | | x | x | x | x |
| GET | `/api/platform/guardrail-findings` | | | | | x | x | x | x |
| GET | `/api/platform/teams` | | | | | x | x | x | x |
| GET | `/api/platform/accounts` | | | | | x | x | x | x |
| GET | `/api/platform/roles` | | | | | x | x | x | x |
| GET | `/api/platform/routes` | | | | | x | x | x | x |
| GET | `/api/platform/provider-accounts` | | | | | x | x | x | x |
| GET | `/api/platform/tool-servers` | | | | | x | x | x | x |
| GET | `/api/platform/change-requests` | | | | | x | x | x | x |
| GET | `/api/platform/audit-log` | | | | | x | x | x | x |
| GET | `/api/platform/audit-log/check` | | | | | x | x | x | x |

## All teams: changing

| | Address | Viewer | Developer | Manager | Admin | Platform Viewer | Platform Developer | Platform Manager | Platform Admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| POST | `/api/platform/accounts` | | | | | | | | x |
| POST | `/api/platform/accounts/{person_id}/new-password` | | | | | | | | x |
| POST | `/api/platform/accounts/{person_id}/disable` | | | | | | | | x |
| POST | `/api/platform/accounts/{person_id}/enable` | | | | | | | | x |
| POST | `/api/platform/teams` | | | | | | | | x |
| PUT | `/api/platform/teams/{team_id}` | | | | | | | | x |
| GET | `/api/platform/health` | | | | | x | x | x | x |
| PUT | `/api/platform/key-rules` | | | | | | | | x |
| PUT | `/api/platform/teams/{team_id}/admins/{person_id}` | | | | | | | | x |
| PUT | `/api/platform/teams/{team_id}/caps/{period}` | | | | | | | | x |
| PUT | `/api/platform/teams/{team_id}/refund-rules` | | | | | | | | x |
| DELETE | `/api/platform/teams/{team_id}/refund-rules` | | | | | | | | x |
| POST | `/api/platform/roles` | | | | | | | | x |
| PUT | `/api/platform/roles/{role_id}` | | | | | | | | x |
| DELETE | `/api/platform/roles/{role_id}` | | | | | | | | x |
| POST | `/api/platform/routes` | | | | | | x | x | x |
| PUT | `/api/platform/routes/{route_id}` | | | | | | x | x | x |
| DELETE | `/api/platform/routes/{route_id}` | | | | | | x | x | x |
| PUT | `/api/platform/teams/{team_id}/provider-accounts/{account_id}/data-level` | | | | | | | | x |
| DELETE | `/api/platform/teams/{team_id}/provider-accounts/{account_id}/approval` | | | | | | | | x |
| PUT | `/api/platform/teams/{team_id}/tool-servers/{server_id}/data-level` | | | | | | | x | x |
| DELETE | `/api/platform/teams/{team_id}/tool-servers/{server_id}/approval` | | | | | | | x | x |
| POST | `/api/platform/models/{model_id}/prices` | | | | | | | | x |
| PUT | `/api/platform/change-requests/bigger-caps/{request_id}` | | | | | | | x | x |
| PUT | `/api/platform/change-requests/endpoints/{request_id}` | | | | | | | x | x |
| PUT | `/api/platform/change-requests/tools/{request_id}` | | | | | | | x | x |
