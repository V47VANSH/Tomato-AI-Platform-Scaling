# Product: who uses it, how it is shown, and what must be true

**Version:** 3

Two groups of people meet this software and never share a screen. **Tomato's customers** talk to the refund agent in a support chat.
**Tomato's employees** run everything behind it in the console, which is an internal tool. Product teams' own apps use the gateway.

## The parts and their users

| Part | Used by | To do what | Gets in with |
|---|---|---|---|
| **Support chat**, a page of its own | Customers | Ask about an order, ask for a refund | A customer sign-in. No console account, role or API key |
| **Console** | Employees only | Manage teams, budgets, prompts, agents, and see cost and traces | Company account (Supabase login), with one role per team |
| **Gateway API** | Product teams' apps, and our agents | Send every LLM request | The team's API key |
| **MCP server** | Employees with an AI assistant | Ask "which team spent the most yesterday?" | A personal report key, which every role can make. Read only |

The chat is a demonstration of what Tomato's customer app would contain, so its customers and orders are invented and signing in
means choosing one of them. In real use, Tomato's app signs the customer in and tells us who it is.

## Employees, by role

| Who | Example | Uses the console to |
|---|---|---|
| Platform Admin | Head of the AI platform | Add providers and teams, set each team's **budget cap** |
| Platform Manager | Platform lead | Approve requests for a bigger cap or a new tool |
| Team Admin | Head of customer support | Add people, applications and keys, decide who may use what the team has, set budgets within the cap |
| Team Manager | Support shift lead | **Decide large customer refunds**, set budgets within the cap, release new prompt versions |
| Team Developer | Engineer in the support team | Build and test the refund agent, its prompts and documents |
| Team Viewer | Analyst | See usage and cost |

A Platform role gives no right to decide a team's refunds. Full list: [ADR 0015](decisions/0015-roles-and-permissions-v2.md).

## Two kinds of approval

| | Customer refund | Internal request |
|---|---|---|
| Asked by | A customer, in the chat | An employee, in the console |
| Example | ₹740 back for a cold order | Raise the support team's cap from ₹20,000 to ₹30,000; use a model of another team; release a new prompt |
| Decided by | The rules in code up to ₹500; above that, one Manager or Admin of the support team | Caps and new tools: a Manager or Admin of the Platform team. Access: whoever manages the thing. Releases and an agent's tool calls: a Manager or Admin of the employee's own team |
| Extra rule | A hard ceiling that nobody can approve | Not the employee who asked. A team can switch this off for releases only |

## Demo, start to finish

Needs three browser windows: the support chat, the console as a support Manager, and the console as a Platform Admin. All amounts are
examples.

| Step | Window | Do | Shows |
|---|---|---|---|
| 1 | Platform Admin | Open Teams, show Customer Support and its cap | 40 teams, each with its own limits |
| 2 | Chat | As customer Asha: "My ₹180 dessert was missing", with a phone number in the message | The agent reads the order and policy, refunds at once, and names the rule |
| 3 | Support Manager | Open that conversation in Agent sessions | Each step, model, cost and time. The phone number is hidden |
| 4 | Chat | Ask for ₹740 back for a cold order | "Sent to our team." Nothing is paid yet |
| 5 | Support Manager | Open Approvals, read the reason, approve | The chat tells Asha that the refund is made |
| 6 | Chat | Ask about another customer's order | "Not found", whatever the wording |
| 7 | Terminal | Send a request with `X-Tomato-Chaos: fail-provider=<name>` | It is still answered, by another provider. The trace shows the fallback |
| 8 | Support Manager | Compare prompt v1 and v2, promote v2, chat again | A new version is live without a deployment |
| 9 | Support Manager | Ask for a bigger cap. Try to approve it: there is no such button | Internal requests need a second person |
| 10 | Platform Admin | Approve it, then open Overview and Audit log | Spend by team, p50 and p95, and who changed what |

Steps 9 and 10 need two employee accounts, because one asks and the other approves. For step 8, the demo team has approval of releases
switched off; it is on by default.

## Requirements

IDs M1 to M8 and G1 to G3 are those of the project brief. X1 to X20 and P1 to P11 are our own additions.

### Fixed contract

These are used by the evaluators' automated tests and must not change.

| Item | Exact behaviour |
|---|---|
| Chat endpoint | `POST /v1/chat/completions`, OpenAI-compatible, with `stream: true` and `tools` supported |
| Authentication | Key in `Authorization: Bearer <key>` |
| Chaos hook | Header `X-Tomato-Chaos: fail-provider=<name>` makes that provider count as failing for that request |
| Create a team | `POST /api/eval/team` with optional `rpm`, `budget_inr`, `blocked_topics` returns `{"api_key"}` |
| List providers | `GET /api/eval/providers` returns `{"providers": ["<name>", ...]}`, the names the chaos header accepts |
| Unknown model name | Any model name the gateway does not know, such as `auto`, routes by the team's policy |
| Test hooks | Enabled by an environment flag on the deployment (`TOMATO_EVAL_HOOKS`), off by default. [How they are protected](decisions/0028-test-hooks-v1.md) |

### Mandatory

| ID | Requirement | Done when this is proven | Points |
|---|---|---|---|
| M1 | Chat completions, streaming and tool calls over at least 2 real providers, per-team keys | The official OpenAI SDK works unchanged against every provider: plain, streamed, and with tools | 15 |
| M2 | Cheapest, fastest and best-quality policies; fallback on 429, 5xx and timeout; retries, backoff, breaker | Failing any one provider with the chaos header still returns a valid answer; breaker opens, half-opens and closes in a test with a fake clock | 15 |
| M3 | Token and ₹ budgets per team, requests per minute per key, clear 429s, accurate usage | With `rpm: N`, request N+1 inside a minute gets 429; 50 parallel requests cannot overspend a budget by more than one request; recorded tokens equal the provider's | 10 |
| M4 | Embedding cache with threshold and TTL, isolated per team, hit-rate metric | Paraphrases hit; near-misses such as order 1042 against 1043 never hit; team B never sees team A's answer | 8 |
| M5 | Redaction of phone, email, Aadhaar, PAN; blocked topics; JSON-schema output with one repair | Raw values are absent from the mock provider's request log and from every trace; bad JSON is repaired once, then reported clearly | 12 |
| M6 | Versioned prompts with variables, datasets, v1 against v2 on 2 models, promotion without deploy | A comparison run shows accuracy, latency and cost for all four combinations; promoting changes the next request with no restart | 12 |
| M7 | A trace per request; dashboard with p50, p95, error rate, spend by team | Stopping the ingester does not slow or fail requests, and its backlog is written after restart | 10 |
| M8 | Refund agent with tools on a mock orders database, through the gateway. Customers reach it in a separate support chat | Every scenario in the agent dataset ends in the expected decision, with one linked trace view per conversation | 8 |
| — | Deployment, load test, docs, tests | Live links work from a clean browser; numbers are in the README | 10 |

### Good to have

| ID | Requirement | Done when |
|---|---|---|
| G1 | Console for teams, keys, budgets, policies | Each can be created and changed in the browser and takes effect without a restart |
| G2 | 50 concurrent streams, gateway overhead p95 under 50 ms | A repeatable script produces the numbers; provider time is measured and excluded |
| G3 | Shadow traffic with a comparison report | The caller's latency is unchanged with shadowing on, and the report compares both models |

### Bonus (up to 30)

| Feature | Done when |
|---|---|
| MCP server over the platform | "Which team spent the most yesterday?" is answered from an MCP client |
| A/B routing with online metrics | Traffic splits by weight, and each arm shows latency, errors, cost and feedback |
| PII detection for Hindi text | Devanagari digits and Hindi context are redacted by tests in Hindi |

### Production quality

The aim is a product a real client could run, not a demo. These apply to everything above.

| ID | Requirement | Done when |
|---|---|---|
| P1 | Limits stay correct with several gateways | The rate-limit and budget tests pass against two copies at once |
| P2 | No single internal failure stops LLM traffic | Every row of the [failure table](operations-v5.md#when-something-fails) passes under load |
| P3 | Teams are isolated | For every team-owned record, another team's key and login get nothing, also with the application filter removed |
| P4 | Overload is refused quickly and fairly | At twice the allowed load, other teams keep their speed and refusals take under 50 ms |
| P5 | Releases do not drop requests | Replacing gateways one at a time under load gives zero failed requests |
| P6 | Data can be restored | A backup is restored into an empty database and the totals match |
| P7 | Scale claims are measured | Load reports for 50 and 500 streams, with machine and commit |
| P8 | No spend goes unrecorded | After Redis is wiped under load, the ledger matches the mock provider's own count |
| P9 | Every action has a name on it | Each sensitive action shows who did it and on whose behalf, and an edited or removed audit row is detected |
| P10 | Reports cannot stop traffic | A slow dashboard query during a schema change causes no failed request |
| P11 | No secret or personal data in any record | Planted keys, tokens and personal data are found in none of the four records |

### Beyond the brief: console features modelled on TrueFoundry

**One idea holds them together.** Everything a team can use has an owner and an access list, is switched on or off one by one, and can be put into an own mix under one name
([0041](decisions/0041-one-way-to-give-access-v2.md)). Whoever has learned it for models knows it for tools, knowledge, guardrails, prompts and agents.

| | The box, with its access list | In it, each one on or off | Your own mix under one name |
|---|---|---|---|
| Models | Provider account | Model | Virtual model |
| Tools | MCP server | Tool | Virtual MCP server |
| Knowledge | Knowledge base | Document | Combined knowledge base |
| Guardrails | Group | Guardrail | Policy |
| Prompts and skills | Folder | Prompt, skill | |
| Agents | | Agent | |

They follow what the TrueFoundry console offers, based on
[self-hosted models](https://www.truefoundry.com/docs/ai-gateway/self-hosted-models),
[virtual models](https://www.truefoundry.com/docs/ai-gateway/virtual-model),
[MCP gateway](https://www.truefoundry.com/docs/ai-gateway/mcp/mcp-overview) and
[virtual MCP servers](https://www.truefoundry.com/docs/ai-gateway/virtual-mcp-server) in their documentation.

| ID | Feature | Done when |
|---|---|---|
| X1 | **Custom models.** An admin adds any OpenAI-compatible endpoint with a name, URL, credential, price and capabilities, tests it, and uses it in virtual models | A model added in the console answers a gateway request with budgets, guardrails and traces applied |
| X2 | **MCP registry.** An admin registers a remote MCP server, sees and tries its tools, switches them on or off, and grants teams access. An HTTP API can be imported from its OpenAPI document | New and changed tools are off until reviewed. A granted team can call a tool through our endpoint with its own key; another team cannot |
| X3 | **Virtual MCP servers.** Chosen tools from several servers appear as one | A tool left out of the selection is neither listed nor callable |
| X4 | **Accounts and roles.** Supabase login. Four default roles, the same in every team; custom roles; tools and knowledge chosen per role; a built-in Platform team | Every role is tested against every action. A role change or revoked key takes effect within 1 second, 10 at most. No employee can approve their own request, no customer can reach the console, and a member of one team gets 404 for another team's records |
| X5 | **Refund-policy knowledge.** The refund agent looks up the policy and cites it | The cited passage supports the decision in every refund scenario |
| X6 | **Managed knowledge bases.** Teams upload and manage documents, for themselves or for the whole company: versions, a second person for a new one, an end date, Markdown, text, PDF and Word | A document answers a question for those who were given it, and a search by anybody else never returns it. A company policy is quoted by another team's agent. An old version is not found any more |
| X7 | **Custom agents.** A team saves an agent as a prompt, a model or virtual model, MCP tools with approval rules, knowledge bases and limits. It can be tested, published, called by API and taken back a version | A new agent made only in the console answers through the gateway; a tool it was not given is refused; an approval for one call does not allow a different one |
| X8 | **System health and capacity.** Live resources, queues and provider quota, with alerts and time until a limit | Stopping a service or filling a queue shows on the page and raises its alert |
| X9 | **Access lists.** One way to say who may use, manage or approve a thing, until when. "My access", and "Ask for access" | A model given to one team can neither be seen nor called by another. An approved request works within a second, and an end date counts to the second |
| X10 | **Applications.** Each has an owner, keys, a role, an access list and an off switch | Switching one off stops all its keys within a second |
| X11 | **Provider accounts.** Several for one provider, added in the console, from a list of known models with prices. A team can bring its own. Also embeddings, OpenAI's responses, Anthropic's messages, re-ranking, moderation, and any other web service behind the company's key | A second account for the same provider works without a restart. A coding assistant that speaks Anthropic's format works through the gateway |
| X12 | **Virtual models in detail.** A fixed order; for each model its tries, the errors that go on to the next one, other settings and headers, and a condition; a slow model moves back; a conversation stays with its model | The console shows which model would answer now, and why. A model that becomes slow is asked last, and comes back by itself |
| X13 | **Guardrail policies.** Guardrails in groups, and policies that say for whom, for what and where they run: question, answer, before and after a tool, and passages from documents. Tried on past requests before they count | A company rule stops a secret in the question, in a streamed answer and around a tool, and no team can remove it |
| X14 | **Limits for anybody.** Budgets and rate limits for the company, a team, a person, an application, an agent or a model; refuse or only warn; exceptions; messages on the way | A person's budget warns at 75% and stops at 100%, also with 50 requests at once |
| X15 | **Tools with one's own login.** Each person signs in at the other system, and an agent acts there under that person's name | Two people use the same server, and each sees only their own data |
| X16 | **Data levels.** Public, internal, confidential, restricted: for knowledge, tools and models. The level of a conversation is the highest of what is in it | A confidential document cannot reach a model that is not allowed for it, also not three turns later |
| X17 | **Skills, timetables, memory and helpers for agents**, and agents that run elsewhere, with an owner, access and an off switch | An agent made only in the console runs every morning. One that runs elsewhere is stopped within a second |
| X18 | **Who reads what, and what is kept.** Rules for reading other people's requests, for keeping texts, downloads, feedback, and sending everything on to another system | An auditor sees all numbers and no text |
| X19 | **Settings as a file.** Everything can go out as a file, be changed, checked and applied. Keys that renew themselves, security rules, first steps for a new company | A file that was not changed changes nothing. A file with a mistake changes nothing either, and says where it is |
| X20 | **Given but never used.** What somebody may use and has not used for weeks, to be taken back with one click | A grant without use for 30 days is on the list |

Left out on purpose: running models on own graphics cards, and MCP servers that run on ours. Both would be products of their own, and what runs elsewhere can be connected. Company login
(SAML, SCIM), images, audio, batch and fine-tuning, and running code for agents wait for a client who needs them.
