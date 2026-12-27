# Decision records

Each record states the problem, the choice, what else was considered and what the choice costs. Everything below that size is in
[smaller choices](smaller-choices.md), one line with its reason for each.

- **A correction** to a record gives it a new version, as for every [document](../../CONTRIBUTING.md#the-documents-are-nearly-frozen).
- **A different choice** is a new record with the next number. The old one is marked **Superseded** and moves to `docs/archive/decisions/`.

## Choices that were replaced

The design changed several times before any code. The reasons matter as much as the result:

| First idea | Replaced by | Why |
|---|---|---|
| Embeddings from Gemini | Our own small model ([0004](0004-local-embedding-model-v1.md)) | A network call on every request |
| Admin and viewer passwords in the environment | Supabase login ([0014](0014-supabase-login-v3.md)) | Shared passwords cannot separate 40 teams |
| Refuse all requests when Redis is down | Limited service ([0019](0019-redis-outage-v1.md)) | Would have repeated the outage we were asked to fix |
| Dashboard over raw traces, in the main database | Summaries, separate database ([0021](0021-telemetry-at-scale-v1.md), [0023](0023-separate-telemetry-database-v1.md)) | Slow, and able to block keys and money |
| Semantic cache on for everyone | Off until chosen ([0009](0009-semantic-cache-safety-v1.md)) | No similarity threshold is safe alone |
| Platform and team roles, then eight roles | Four roles in every team ([0015](0015-roles-and-permissions-v2.md)) | Simpler to explain, and custom roles cover the rest |
| A list for each kind of thing: tools for roles, knowledge for roles, servers for teams | One access list for everything ([0041](0041-one-way-to-give-access-v2.md)) | Seven kinds of things would have needed seven ways, and models had none |
| Customer chat as a console page | A separate public page ([0027](0027-customers-and-employees-v2.md)) | The console is for employees only |
| MCP gateway in Python | Go ([0002](0002-go-python-typescript-v1.md)) | It does the same checks as the LLM gateway, so the security code is written once |
| Capacity of 5 requests a second | 17 ([operations](../operations-v5.md#capacity-plan)) | The brief's test size was mistaken for a traffic forecast |

## Index

| No. | Decision | Status |
|---|---|---|
| [0001](0001-one-repository-several-services-v1.md) | One repository, several services | Accepted |
| [0002](0002-go-python-typescript-v1.md) | Go for traffic, Python for AI work and administration, TypeScript for screens | Accepted |
| [0003](0003-postgres-and-redis-only-v1.md) | Postgres and Redis only | Accepted |
| [0004](0004-local-embedding-model-v1.md) | Run the embedding model ourselves | Accepted |
| [0005](0005-provider-adapters-v1.md) | Start from OpenAI-format endpoints, add native adapters only on evidence | Accepted |
| [0006](0006-money-and-budgets-v1.md) | Micro-rupees, reserve then settle | Accepted |
| [0007](0007-exact-rate-limit-window-v1.md) | Exact sliding window for requests per minute | Accepted |
| [0008](0008-circuit-breaker-and-chaos-v1.md) | Breaker per model in memory, separate breaker for chaos | Accepted |
| [0009](0009-semantic-cache-safety-v1.md) | A cache hit must pass exact checks before the similarity check | Accepted |
| [0010](0010-pii-placeholders-v1.md) | Replace personal data with placeholders and restore it for the caller | Accepted |
| [0011](0011-custom-models-and-mcp-v2.md) | Models of one's own use the normal pipeline; MCP gets its own service | Accepted |
| [0012](0012-settings-refresh-v1.md) | Settings snapshot in memory, refreshed by message and by timer | Accepted |
| [0013](0013-console-hosting-v1.md) | Console on Vercel, reached through its own server side | Accepted |
| [0014](0014-supabase-login-v3.md) | Supabase Auth for login only | Accepted |
| [0015](0015-roles-and-permissions-v2.md) | Four roles, the same in every team, and custom roles when needed | Accepted |
| [0016](0016-database-location-v1.md) | Keep our own Postgres; Supabase remains an option for deployment | Accepted |
| [0017](0017-managed-knowledge-v1.md) | Knowledge bases owned by teams, searched as a tool | Accepted |
| [0018](0018-agents-and-approvals-v1.md) | Agents are saved configurations; risky actions wait for a person | Accepted |
| [0019](0019-redis-outage-v1.md) | Keep serving, within strict limits, when Redis is down | Accepted |
| [0020](0020-resource-monitoring-v1.md) | Prometheus for resources, shown in our console | Accepted |
| [0021](0021-telemetry-at-scale-v1.md) | Partitioned traces, separate bodies, ready-made summaries | Accepted |
| [0022](0022-usage-journal-v1.md) | Write usage to disk as well as Redis | Accepted |
| [0023](0023-separate-telemetry-database-v1.md) | Traces in their own database, money beside teams and keys | Accepted |
| [0024](0024-identities-and-audit-v2.md) | Agents and services have their own identities | Accepted |
| [0025](0025-fast-access-checks-v1.md) | Opaque keys and short passes, checked in memory | Accepted |
| [0026](0026-logging-and-tracking-v1.md) | Four kinds of record, each with its own rules | Accepted |
| [0027](0027-customers-and-employees-v2.md) | Customers use a separate chat, never the console | Accepted |
| [0028](0028-test-hooks-v1.md) | Test hooks enter through the gateway and are fenced in | Accepted |
| [0029](0029-whole-answers-from-streams-v1.md) | Ask every provider for a stream, also for a whole answer | Accepted |
| [0030](0030-judging-provider-failures-v1.md) | Judge a provider's failure by its meaning, not only by its status | Accepted |
| [0031](0031-one-settings-version-v1.md) | One version for all settings; an unknown key asks for newer settings | Accepted |
| [0032](0032-named-model-has-a-fallback-v1.md) | A model asked for by name also has a fallback | Accepted |
| [0033](0033-copies-of-the-settings-v1.md) | How new settings and broken models reach every gateway | Accepted |
| [0034](0034-two-gateways-behind-a-proxy-v1.md) | Two gateways behind Caddy, on every computer | Accepted |
| [0035](0035-a-gateway-accepts-what-stays-fast-v1.md) | A gateway accepts only as many requests as stay fast | Accepted |
| [0036](0036-how-personal-data-is-found-v1.md) | Find personal data with rules inside the gateway | Accepted |
| [0037](0037-how-blocked-topics-are-found-v1.md) | Find blocked topics by their words first, then by their meaning | Accepted |
| [0038](0038-records-enter-through-functions-v1.md) | Usage and traces enter the database only through functions | Accepted |
| [0039](0039-what-happens-after-lost-records-v1.md) | After Redis lost something, the ledger fills the counters and the journal fills the ledger | Accepted |
| [0040](0040-related-words-for-common-topics-v1.md) | Common topics bring their related words, and meaning stays off | Accepted |
| [0041](0041-one-way-to-give-access-v2.md) | One way to give access to everything | Accepted |
| [0042](0042-provider-accounts-v2.md) | Provider accounts are added in the console, by any team | Accepted |
| [0043](0043-anthropics-format-v2.md) | Anthropic's format in both directions, with the original beside our own shapes | Accepted |
| [0044](0044-openais-responses-format-v1.md) | OpenAI's Responses format is translated, and nothing is stored | Accepted |
| [0045](0045-models-that-do-not-chat-v1.md) | Embeddings, reranking and moderation pass through the same steps as chats | Accepted |
| [0046](0046-rules-of-routes-v1.md) | A route has rules for each of its models | Accepted |
| [0047](0047-data-levels-v1.md) | Data only goes to models that may get it | Accepted |
| [0048](0048-explain-v1.md) | The gateway explains where a request would go | Accepted |
| [0049](0049-web-services-v1.md) | Other web services are called through the gateway too | Accepted |
| [0050](0050-guardrail-groups-and-policies-v1.md) | Guardrails are groups of checks, and policies say when they run | Accepted |
| [0051](0051-checks-that-ask-somebody-v1.md) | A check can ask a moderation model or the company's own program | Accepted |
| [0052](0052-limits-and-alerts-v1.md) | Limits for persons, applications, models and the company, and alerts before they are reached | Accepted |
| [0053](0053-tool-servers-v1.md) | Tools have a gateway of their own, and each one is approved, switched on and given to somebody | Accepted |
| [0054](0054-web-services-as-tools-v1.md) | An ordinary web service becomes tools, from its OpenAPI document | Accepted |
| [0055](0055-sign-in-per-person-v1.md) | At some tool servers everybody works with their own account | Accepted |
| [0056](0056-approval-of-calls-v1.md) | A person allows single calls of tools, with exactly these values | Accepted |
| [0057](0057-knowledge-for-the-company-v1.md) | Knowledge for the whole company, where a second person approves each new version | Accepted |
| [0058](0058-the-level-stays-with-the-conversation-v1.md) | What a sensitive tool said stays sensitive for the whole conversation | Accepted |
| [0059](0059-agents-are-applications-v1.md) | An agent is an application that thinks: no key, versions, and only what it and its person may do | Accepted |
| [0060](0060-what-is-kept-v1.md) | A team decides how long its texts are kept, and who reads them | Accepted |
| [0061](0061-safer-keys-v1.md) | A key works only from its networks, can be renewed, and follows rules of the company | Accepted |
| [0062](0062-settings-as-a-file-v1.md) | A team can take out all its settings as one file, change it, check it and apply it | Accepted |
| [0063](0063-traces-for-another-system-v1.md) | A copy of the numbers of each request can go to another system for monitoring | Accepted |
| [0064](0064-a-judge-for-the-cache-v1.md) | Two questions share an answer only if a small logic model is sure that they ask the same | Accepted |
| [0065](0065-saved-prompts-v1.md) | Prompts have versions and labels, and a second person approves what goes into production | Accepted |
| [0066](0066-evaluations-v1.md) | The same questions for several versions and models, asked through the gateway behind live requests | Accepted |
| [0067](0067-refunds-for-customers-v1.md) | The refund agent asks, and rules in code decide what is paid | Accepted |
| [0068](0068-numbers-for-assistants-v1.md) | Our own tool server answers questions about spending and delay, with a report key | Accepted |
| [0069](0069-shadows-and-shares-v1.md) | Copies of requests try a model after the caller has the answer, and one report compares the models of a route | Accepted |
| [0070](0070-usual-names-v1.md) | The console uses the names that other gateways use, and explains each page and the way of a request | Accepted |
| [0071](0071-visitors-v3.md) | Visitors try the platform with two shared accounts, behind two buttons or with published logins | Accepted |
| [0072](0072-deployment-by-pipeline-v1.md) | A push to main reaches the server by itself, if every check has passed, and is taken back if it does not start | Accepted |
| [0073](0073-limits-for-provider-accounts-v1.md) | A limit can count for a provider account, and a used-up one sends requests to another account | Accepted |
| [0074](0074-kubernetes-for-many-gateways-v1.md) | Files for Kubernetes that add gateways by themselves, tested; the demo stays on one server | Accepted |

New record: copy the headings of an existing one, use the next number and version 1, and add a row here in the same commit.
