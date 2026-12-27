# Architecture

**Version:** 4

## The short version

The **gateway** is the only service a caller waits for. It checks the key, applies the team's rules, calls a provider
and streams the answer back. Everything else either prepares its settings beforehand or processes its records
afterwards.

```mermaid
flowchart LR
  Apps[Product teams<br/>any OpenAI SDK] -->|/v1/chat/completions| PX[Proxy] --> GW
  Cust[Customers] --> Chat[Support chat] --> Agent
  Agent[Agent runtime] --> GW
  Agent --> K[(Postgres<br/>knowledge)]
  Evals[Eval runner] --> GW
  Admin[Employees] --> Portal[Console] --> CP[Control plane]
  Portal -->|sign in| SB[Supabase Auth]
  GW --> J[(Usage journal<br/>on disk)]

  subgraph Data plane
    GW[Gateway<br/>two or more] --> R[(Redis)]
    GW --> EMB[Embedder]
    GW --> C[(Postgres<br/>cache)]
  end

  GW --> P1[Gemini]
  GW --> P2[Groq]
  GW --> P3[OpenRouter]
  GW --> P4[Custom models]

  R -->|usage and trace streams| ING[Ingester] --> T[(Telemetry<br/>database)]
  ING --> D
  CP --> D[(Postgres<br/>control, billing)]
  CP -->|settings snapshot| GW
  CP -->|sealed copy, change messages| R
  CP --> T
  Evals --> D

  Clients[MCP clients] --> MCP[MCP gateway]
  Agent --> MCP
  MCP --> Tools[Registered MCP servers]
  MCP --> CP
```

Customers see only the support chat; employees see only the console. [Who uses what](../product-v3.md) lists every user and the demo.

Telemetry is its own database. The other Postgres boxes are separate schemas in the main one.

## Services

| Service | Language | Port | Single responsibility | If it stops |
|---|---|---|---|---|
| `proxy` | Caddy | 8090 | Share requests between the gateways, and leave out one that is not ready ([ADR 0034](../decisions/0034-two-gateways-behind-a-proxy-v1.md)) | Nobody reaches the gateways. A large installation uses the cloud's load balancer instead |
| `gateway` | Go | 8090, inside the network | Serve LLM requests | At least two copies run, so losing one only breaks its open streams |
| `ingester` | Go | 8091, inside the network | Move usage and traces from Redis to Postgres, and add usage that only a gateway's journal still has ([ADR 0039](../decisions/0039-what-happens-after-lost-records-v1.md)) | Requests continue; the dashboard is late, then catches up |
| `control-plane` | Python | 8000 | Own all settings and the console's API | Requests continue on the last settings; nothing can be edited |
| `eval-runner` | Python | none | Run comparison jobs through the gateway | Runs wait in the queue |
| `embedder` | Python | 8300 | Turn text into a vector on our own CPU | Requests continue without the semantic cache |
| `mcp-gateway` | Go | 8100 | Registry, access control and proxy for MCP tools; the platform's own MCP server | Tool calls fail; LLM requests continue |
| `agent-runtime` | Python | 8200 | Run saved agents, index and search knowledge; the refund agent is the first | Agents stop; LLM requests continue |
| `portal` | TypeScript | 3000 | The console for employees; separately, the support chat for customers | No screens; the APIs continue |
| `mock-provider` | Go | 8900 | Predictable fake provider for tests and load tests | Test use only, never in a real team's route |
| `mock-login` | Python | 8901 | Pretend login service with the addresses of Supabase Auth that we use | Test use only |

Local Postgres is on 5433 and Redis on 6380, so they do not clash with a Postgres already using 5432.

## Where the files are

```
gateway/                 Go module for everything live traffic passes through
  cmd/                   one small start-up program per service: gateway, mcpgateway, ingester, mockprovider
  internal/              the work itself, one folder per job (listed under "Gateway modules")
platform/                Python workspace
  services/              control_plane, eval_runner, embedder, agent_runtime
  packages/              code the services share: common, database
portal/                  Next.js: the console for employees and the support chat for customers
contracts/               API and event formats, agreed between services
tests/                   tests that cross services: contract, privacy, chaos, load, mutation, and their data sets
infra/                   database start-up, proxy and deployment files
scripts/                 small checks and helpers, in Python
docs/                    the design: these documents, their decisions, older versions and the change log
compose.yaml             starts everything on one computer
```

Inside `portal/src`: `app/` has a folder for each page, `control-plane/` the client made from the API, `session/` the sign-in, `components/` and `words/` what the pages share. `portal/e2e/` holds the tests
in a real browser. Unit tests sit beside the code they test.

## One request, step by step

```mermaid
sequenceDiagram
  autonumber
  participant A as Caller
  participant G as Gateway
  participant R as Redis
  participant E as Embedder + cache
  participant P as Provider
  participant I as Ingester
  A->>G: POST /v1/chat/completions
  G->>G: Look up key and team rules in memory
  G->>G: Redact PII, check blocked topics, fill prompt template
  G->>R: One script: rate limit + budget reservation
  R-->>G: Allowed, or the reason for a 429
  G->>E: Exact match, then meaning match (if cacheable)
  E-->>G: Miss
  G->>P: Try candidates in order
  P-->>G: Tokens
  G-->>A: Stream the answer
  Note over G,A: Hot path ends when the last byte is sent
  G->>R: Settle real cost, append usage and trace
  I->>R: Read in batches
  I->>I: Write to Postgres
```

**The hot path ends when the last byte reaches the caller.** Cost settlement, the trace, the cache write and any shadow
request happen after that point.

What the hot path may touch, and what happens when it is unavailable:

| Dependency | Time limit | If unavailable |
|---|---|---|
| Settings in memory | none | Always present after start-up. Only a key that is not in them asks the control plane, for 2 s at most |
| Redis admission script | 100 ms, asked up to five times while the answer is only late | Degraded mode, at once after a clear error or when nobody got an answer in time: keep serving with limits counted in memory and a small spending allowance ([ADR 0019](../decisions/0019-redis-outage-v1.md)) |
| Embedder and cache lookup | 60 ms total | Treated as a miss |
| Provider | 2 s to connect, 10 s to first token, 60 s for one attempt | Next candidate |
| All attempts together | None begins later than 30 s after the request arrived | 503 with `Retry-After`. So nobody waits longer than 90 s |

The gateway always asks the provider for a stream, also when the caller wants the whole answer: only a stream shows early that a provider is alive ([ADR 0029](../decisions/0029-whole-answers-from-streams-v1.md)).

These are cut-offs for a bad moment, not normal times. In normal running, everything we add together must stay under 50 ms for 95% of requests.

## Gateway modules

Rules are pure functions. Anything that talks to the network sits behind an interface.

```
gateway/
  cmd/gateway, cmd/ingester, cmd/mcpgateway, cmd/mockprovider     start-up and wiring only
  internal/
    api/          HTTP handlers, SSE writing, test hooks
    chat/         the shapes of requests, answers, stream pieces and errors
    pipeline/     the ordered steps of one request, its bill and its trace
    auth/         key and pass checks, role lookup
    config/       settings snapshot, refresh, and copies for a start without the control plane
    sealed/       encryption of these copies
    shared/       what gateways hear through Redis: new settings, broken models
    routing/      candidate ordering: cheapest, fastest, best quality, weighted
    resilience/   retry, backoff, fallback, circuit breaker
    providers/    Provider interface, OpenAI-format adapter, per-provider differences
    limits/       rate limit and budget scripts
    journal/      a copy of all usage on the gateway's own disk
    records/      the shapes of usage records and traces
    telemetry/    sends the traces to Redis, from a bounded buffer
    ingester/     moves usage and traces from Redis into the databases
    guardrails/   PII, topics, JSON-schema validation and repair
    cache/        fingerprint, entity guard, lookup, store
    prompts/      template rendering
    overload/     concurrency limits
    startup/      reads the environment, connects the parts, stops them in order
    mockprovider/ the pretend provider for tests
    memoryguard/  ends a test that uses too much memory
    mcp/          MCP registry, tool permissions, virtual servers, forwarding
```

The main extension points:

```go
// Provider hides one upstream API behind the OpenAI request shape.
type Provider interface {
    Name() string
    Stream(ctx context.Context, request chat.Request) (Stream, error)
}

// Strategy orders the candidates of a route. It does no I/O.
type Strategy interface {
    Order(candidates []Candidate, situation Situation) []Candidate
}
```

`Stream` returns when the first words are there. `providers.Collect` turns it into a whole answer.

Adding a provider means adding one `Provider`. Adding a policy means adding one `Strategy`. Neither changes the
pipeline. Guardrails have no common interface: hiding personal data, refusing a topic and checking a format need different things, so each
is a function of its own.

## Python and console structure

Each Python service has the same layers, and dependencies point inwards only:

```
api/ (FastAPI routes)  ->  services/ (use cases)  ->  domain/ (entities and rules)
                                   ^
                    repositories/ (Postgres) and clients/ (HTTP, Redis)
```

The console is a Next.js app. Pages call the control plane through one typed client generated from its OpenAPI
document, so a changed field breaks the build and not the user.

## Behaviour of each area

### Routing and resilience

A route holds an ordered list of candidate models and one strategy.

| Strategy | Order |
|---|---|
| Cheapest | Lowest expected ₹ for this request, from the price table |
| Fastest | Lowest recent time to first token. One request in twenty goes to a model whose speed is not known yet |
| Best quality | Highest quality score, from our eval runs or set by an admin |
| Weighted | Random by weight, stable per session; used for A/B tests |

A request can name a route, a model, or neither. A model that is named is asked first, and the team's default route follows if it fails
([ADR 0032](../decisions/0032-named-model-has-a-fallback-v1.md)). A name that nobody has, such as `auto`, means the default route.

Candidates that cannot serve the request are removed first: no tool support when `tools` is present, too small a
context window, or an open breaker.

| Failure | Action |
|---|---|
| Connection error, 5xx | One retry on the same model after a random 100 to 300 ms, then the next candidate |
| Any timeout | Next candidate immediately. The caller has waited enough, and the model would probably be slow again |
| 429 | Next candidate immediately; that model rests for the provider's `Retry-After`, 5 minutes at most. It does not count as a failure |
| Other 4xx | Next candidate only if the fault is ours, such as a bad provider key. The caller's own mistakes are returned as they are. The words count as well as the status: Gemini answers a wrong key with 400 ([ADR 0030](../decisions/0030-judging-provider-failures-v1.md)) |
| Failure after streaming started | A caller who wants the whole answer has seen nothing, so the next candidate is asked. Otherwise an error event ends the stream. Switching models mid-sentence would mix two answers |

```mermaid
stateDiagram-v2
  [*] --> Closed
  Closed --> Open: 5 failures in a row,<br/>or 50% of the last 20 calls within 30 s
  Open --> HalfOpen: after 30 s
  HalfOpen --> Closed: 3 trial requests succeed
  HalfOpen --> Open: any trial fails<br/>(wait doubles, up to 5 min)
```

There is one breaker per provider model. When it opens in one gateway, that gateway tells the others through Redis, and they open theirs for the same time. The chaos header fails the named provider before any network call. Those
failures count towards a separate breaker for the calling key, so a test can watch a breaker open without taking the
provider away from other teams. See [ADR 0008](../decisions/0008-circuit-breaker-and-chaos-v1.md).

### Budgets and limits

One Redis script does both checks in one round trip, so two simultaneous requests cannot both take the last slot. The
real cost replaces the estimate afterwards. Money is a whole number of micro-rupees (₹1 = 1,000,000), because one short
request can cost less than one paisa. See [ADR 0006](../decisions/0006-money-and-budgets-v1.md).

### Overload and fairness

- Each gateway accepts a fixed number of requests at once: 500 on 2 cores, [measured](../../tests/load/README.md). Beyond that it answers 503 with `Retry-After` immediately,
  because a quick refusal is better than a timeout for everyone.
- Each team may use at most a share of that number, so one team's runaway loop cannot starve the other 39.
- Live requests go first. Evals and shadow traffic use only quota that live traffic leaves free.
- Each provider model has its own limit, so one slow provider cannot hold every slot.
- When a caller disconnects, the provider call is cancelled and only the tokens used are charged.
- During a deployment a gateway first says that it is not ready, waits five seconds for the proxy to notice, finishes its open streams, then exits.

### Semantic cache

The cache is off until a team turns it on; only teams made by the test hook start with it on. A cached answer is served only when **all** of these hold:

1. Same team, and same end user when the caller names one.
2. Same fingerprint: model or route, system prompt, earlier turns, tools, response format, sampling settings, prompt version.
3. The last user message is similar enough.
4. Numbers, ids, dates and negations in the two messages are the same.
5. It has not expired.

Never cached: agents, routes marked as personal such as refunds and orders, requests with tools or tool results, explicit temperature above 0.3, anything where PII was found, chaos
requests, and answers that were cut off or failed. See [ADR 0009](../decisions/0009-semantic-cache-safety-v1.md).

### Guardrails

Redaction runs before the cache, the provider and the trace, so none of them ever holds the raw value. The caller gets
the original values back in the answer. When a request needs both streaming and a JSON schema, the gateway collects the
answer, validates it, and only then streams it; a partly sent answer cannot be repaired.

### Prompts and evals

A prompt version never changes once saved. A label such as `production` points to one version. Promoting moves the label,
and the gateway picks it up through the normal settings refresh. The eval runner calls models through the gateway like
any other team, so its cost and latency numbers are the real ones.

### Settings refresh

The gateway loads a full snapshot at start and keeps it in memory. **The database gives all settings one version**, which changes with every change to any of them ([ADR 0031](../decisions/0031-one-settings-version-v1.md)).
A gateway only ever asks "is there something newer than what I have?", and does so

- when Redis says so. The control plane looks at the version twice a second and sends a message
- every 10 seconds, in case a message was missed
- when a caller brings a key it does not know, before that key is refused. So a key works in the same second it is created. If the question fails, the answer is 503 and never "wrong key"

For a start while the control plane is down, there is a copy in Redis and one on each gateway's disk. Both are sealed, so that nobody can read them or add a key
([ADR 0033](../decisions/0033-copies-of-the-settings-v1.md)). See also [ADR 0012](../decisions/0012-settings-refresh-v1.md).

### One way to manage everything

Everything a team can use is a **thing** with one owner and one access list. Models sit in a provider account, tools in an MCP server, documents in a knowledge base: access to the box gives what is in it.
A route, a virtual server or a combined knowledge base is a team's own mix under one name.

```mermaid
flowchart LR
  W[Caller:<br/>team, role, person,<br/>application, agent] --> Q1{Own team's, or given<br/>by the owner, and<br/>not ended?}
  Q1 -->|no| X[Looks as if it<br/>did not exist]
  Q1 -->|yes| Q2{Does the team keep it<br/>for chosen callers?}
  Q2 -->|"no, or the caller is one"| Y[May use it]
  Q2 -->|yes, others| X
```

One function in the database holds this rule, and it answers the console, the gateways' settings and the search in documents. A gateway gets the finished list for each key and each person with the settings, with
the end date of every entry, and only looks it up. Every thing has the same page in the console: Overview, Settings, Access, Try it, How to use it, Usage, History.
See [ADR 0041](../decisions/0041-one-way-to-give-access-v2.md).

### Custom models and MCP

A custom model is stored as a provider with `is_custom` set, and uses the same adapter and pipeline as the built-in ones.
MCP traffic goes through its own service, so a slow tool can never slow an LLM request.
See [ADR 0011](../decisions/0011-custom-models-and-mcp-v2.md).

### Agents and knowledge

An agent is saved configuration run by one shared runtime. Its limits are checked in code at each step: which tools, which
documents, which customer, how much money. The model proposes an action and the runtime decides whether it happens.

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as Agent runtime
  participant G as Gateway
  participant S as Support Manager
  C->>A: My order arrived cold, refund it
  A->>G: Model call
  G-->>A: Use search_knowledge, then lookup_order
  A->>A: Search this team's documents, read this customer's order
  A->>G: Model call with the results
  G-->>A: Use issue_refund, ₹740
  A->>A: Above ₹500, store as waiting
  A-->>C: Sent for approval, citing the policy
  S->>A: Approves in the console
  A-->>C: Refund made
```

See [ADR 0017](../decisions/0017-managed-knowledge-v1.md) and [ADR 0018](../decisions/0018-agents-and-approvals-v1.md).

## Console pages

For employees only. The customer chat is not one of them ([ADR 0027](../decisions/0027-customers-and-employees-v2.md)). Models, tools, knowledge, guardrails, prompts and agents have the same
page for one thing, with the same tab for access.

| Group | Page | Purpose |
|---|---|---|
| Observe | Executive summary | Value, spend against budget, cost per resolved case, incidents ([metrics](../operations-v5.md#metrics)) |
| | Overview | p50, p95, p99, error rate, spend by team, hit rate |
| | Traces | Search requests; open one to see every attempt |
| | Provider health | Breaker states, recent failures, quota used |
| | System health | CPU, memory, connections, queues and copies per service; time until a limit is reached |
| | My access | What I may use, why and until when. Ask for more |
| Gateway | Playground | Send a request and get the matching code snippet |
| | Models | Provider accounts, built-in and custom models, prices, connection test |
| | Routes | Strategy, order, weights, shadow model |
| | Guardrails | Groups of guardrails, and the policies that say where they run |
| Govern | People and roles | Open a team, add a person, pick one role. Make custom roles |
| | Applications and keys | Applications with their owner and access. Create and revoke keys; a key is shown once |
| | Change requests | Access, budget caps, new tools and releases waiting for a second person |
| | Budgets and limits | ₹, tokens, requests per minute |
| | Audit log | Who changed what |
| Prompts | Prompts | Versions, differences, promote |
| | Datasets and evals | Run and compare |
| Tools | MCP servers | Register or import from OpenAPI, try a tool, switch tools on or off, grant access |
| | Virtual servers | Pick tools into one server |
| Agents | Knowledge bases | Upload documents, see indexing state, test a search |
| | Agents | Choose prompt, model, tools, approvals and knowledge; test, publish, go back a version |
| | Agent sessions | Every conversation with its steps, cost and duration |
| | Approvals | Customers' refunds above the limit, and tool calls, waiting for a person |

## Who may do what

Every employee, application and agent has **one role in a team**. Customers have none. The role says what they may do. What they may do it with is in the [access lists](#one-way-to-manage-everything).

| Default role | In short |
|---|---|
| Viewer | Look, and use what they are given |
| Developer | Build and test |
| Manager | Release, decide customers' refunds, set budgets within the cap |
| Admin | Also manage people, applications, keys, roles and access |

Custom roles can be made in the console. The built-in **Platform team** uses the same four roles and runs providers and all teams.
It sets each team's budget cap. An employee cannot approve their own request, such as a bigger cap. Details: [ADR 0015](../decisions/0015-roles-and-permissions-v2.md).

These callers are kept apart ([ADR 0024](../decisions/0024-identities-and-audit-v2.md)):

| Caller | Proves identity with | Checked by |
|---|---|---|
| Customer in the support chat | A 5-minute customer pass, for their own orders only | Agent runtime |
| Employee in the console | Supabase login | Control plane |
| Employee using the playground or an agent | A 5-minute pass from the control plane | Gateway, MCP gateway, agent runtime |
| Application | One of its API keys | Gateway, MCP gateway, agent runtime |
| Employee's own code | Personal development key | Gateway, MCP gateway, agent runtime |
| Employee's AI assistant | Personal report key, read only | MCP gateway, control plane |
| Agent | Its own key, plus the pass of whoever it acts for | MCP gateway, agent runtime |

```mermaid
flowchart LR
  K[API key or pass] --> H[Hash or signature<br/>check]
  H --> I[Team and identity]
  I --> R[Current role]
  R --> Q{Allowed?}
  Q -->|yes| Go[Continue]
  Q -->|no| No[Refuse, record]
  M[(Settings in memory)] --- H
  M --- I
  M --- R
  CP[Control plane] -->|changes, within 1 second| M
```

The whole check uses memory only, so it adds no waiting and works while the database is down. A revoked key, a changed role or a taken-back access takes effect
within a second normally and ten at most. A pass is signed with a key that only the control plane and the gateways have, and the role of this moment counts, not the one from when the pass was made. Details: [ADR 0025](../decisions/0025-fast-access-checks-v1.md).

## Records we keep

| Record | Answers |
|---|---|
| Trace | What happened to this request? |
| Usage | Who spent what? |
| Audit | Who changed or approved what? |
| Service log | Why did our code fail? |

The audit log can only be added to, and an entry is saved together with the change it describes. One id joins the records, and none ever holds a key or unredacted personal data. Details:
[ADR 0026](../decisions/0026-logging-and-tracking-v1.md).

## Security

- API keys are stored as SHA-256 hashes and shown once. They are long random values, so a slow password hash adds nothing.
- A key works only for the uses it was made for, such as LLM requests or spend reports.
- Each service has its own database user, and the database itself keeps teams apart ([how](../database-v5.md#keeping-teams-apart)).
- Provider and MCP credentials are encrypted with AES-GCM; the encryption key exists only in the environment.
- Custom model and MCP addresses are checked against private and cloud-metadata network ranges when saved and when
  connecting. Local addresses need an explicit development flag.
- People sign in through Supabase Auth, on the console's server side, so page scripts cannot read the session. The control
  plane checks every token and then looks up the user's roles in our own database. Whoever signs out ends the session here too, so a stolen copy of it stops at once.
- Every address of the control plane names the right that it needs. If one names none, the service does not start.
- Evaluators get an ordinary account with the Viewer role in the Platform team.
- The test hooks can create teams without a login, as the contract requires. The gateway receives them and the control plane creates the team.
  They are off by default, and limited while on ([ADR 0028](../decisions/0028-test-hooks-v1.md)).
- The control plane's internal addresses are on a port that is never published. Each service has its own token and a list of what it may call.

## Scale and failure

Targets, the capacity plan, behaviour in each outage and what breaks first at 10 times the traffic are in
[operations](../operations-v5.md).

## Glossary

**Hot path.** Everything that runs while a caller is waiting for an answer. It is close to the idea of a "main
thread", with one difference: the gateway serves many requests at once, and each request has its own hot path. It is
a rule about waiting, not about threads. If a step is not needed to produce the answer, it does not belong there.

**Data plane and control plane.** The data plane carries live traffic: that is the gateway. The control plane holds
the settings: teams, keys, budgets, routes, prompts. The console talks to the control plane, and the control plane
tells the gateway what changed. If the control plane goes down, live traffic keeps flowing.

**Trace.** The record of one request: who called, which providers were tried, which one answered, tokens, rupees,
time taken, cache result and guardrail actions.

**Ingester.** A background worker that takes usage and traces from a queue and writes them to the database in batches. It
exists so that the gateway never waits for a database write.

**PII redaction.** PII is personally identifiable information. Before a prompt leaves Tomato, a phone number such as
`98765 43210` becomes `[PHONE_1]`. The provider and our logs see only the placeholder.

**Provider, model, custom model.** A provider is a company or server that answers requests, such as Groq. A model is
one thing it offers. A custom model is any OpenAI-compatible endpoint an admin adds, such as a self-hosted one.

**Route (virtual model).** A name such as `auto` or `support-chat` that stands for an ordered list of real models and a
rule for picking between them. TrueFoundry calls these virtual models.

**Fallback.** Trying the next model when one fails.

**Circuit breaker.** A switch per provider model. After repeated failures it opens, and requests skip that model
immediately instead of waiting for it to fail again. After a pause it lets a few test requests through and closes if
they succeed.

**Semantic cache.** Reuses an earlier answer when a new question means the same thing, not only when it is
letter-for-letter identical. Meaning is compared with embeddings.

**Embedding.** A list of numbers that represents the meaning of a text. Similar meanings give similar lists.

**Guardrail.** A check on what goes in or comes out: redaction, blocked topics, output format.

**Authentication and authorisation.** Authentication proves who someone is, which Supabase does. Authorisation decides what
they may do, which our control plane does.

**RBAC.** Role-based access control: permissions belong to roles, and each person has one role in a team. We have four: Viewer,
Developer, Manager and Admin.

**Thing, box, grant.** A thing is what one can be given access to, such as a model or a document. A box holds things: a provider account, a knowledge base. A grant is one line of an access list: who may use,
manage or approve it, and until when.

**Pass.** A signed note that lasts five minutes and says which person is acting in which team. It lets the gateway trust a console user
without asking anyone. A customer pass does the same for a customer in the support chat, for their own orders only.

**Reserve and settle.** Before a call we set aside its estimated cost. After it we replace the estimate with the real
cost. This stops many simultaneous requests from spending the same rupees twice.

**Degraded mode.** Continuing to work with reduced guarantees while a part is broken, on purpose and within limits.

**p50 and p95.** Half of requests are faster than p50. 95% are faster than p95. p95 shows what slow requests feel like.

**SSE.** Server-Sent Events, the format used to stream an answer piece by piece.

**MCP.** Model Context Protocol, a standard way for AI agents to discover and call tools.

**MCP gateway.** One door for tools, as the LLM gateway is one door for models. A **virtual MCP server** is a chosen
subset of tools from several real servers, presented as one.

**RAG.** Retrieval-augmented generation: find relevant passages in our own documents and give them to the model with the
question, so that it answers from them and can cite them.

**Knowledge base.** A set of documents prepared for that search, with an owner and an access list.

**Custom agent.** A saved choice of prompt, model, tools and knowledge bases that our runtime runs. It is not uploaded code.

**Shadow traffic.** Sending a copy of a real request to a candidate model after the caller already has an answer, to
compare the two without risk.
