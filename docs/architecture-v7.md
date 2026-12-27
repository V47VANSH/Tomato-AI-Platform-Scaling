# Architecture

**Version:** 7

## The short version

The **gateway** is the only service a caller waits for. It checks the key, applies the team's rules, calls a provider
and streams the answer back. Everything else either prepares its settings beforehand or processes its records
afterwards.

```mermaid
flowchart LR
  Apps[Product teams<br/>any OpenAI SDK] -->|/v1/chat/completions| PX[Proxy] --> GW
  Cust[Customers] --> Chat[Support chat] --> Agent
  Agent[Agent runtime] --> GW
  Agent --> EMB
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
  GW --> P4[Accounts that teams<br/>have added]

  R -->|usage and trace streams| ING[Ingester] --> T[(Telemetry<br/>database)]
  ING --> D
  CP --> D[(Postgres<br/>control, billing)]
  CP -->|settings snapshot| GW
  CP -->|sealed copy, change messages| R
  CP --> T
  Evals --> D

  Clients[Programs that use tools] -->|/mcp/server| PX --> MCP[MCP gateway]
  Agent --> MCP
  MCP --> Tools[MCP servers and<br/>web services]
  MCP -->|search in documents| Agent
  MCP --> CP
```

Customers see only the support chat; employees see only the console. [Who uses what](product-v3.md) lists every user and the demo.

Telemetry is its own database. The other Postgres boxes are separate schemas in the main one.

## Services

| Service | Language | Port | Single responsibility | If it stops |
|---|---|---|---|---|
| `proxy` | Caddy | 8090 | Share requests between the gateways, and leave out one that is not ready ([ADR 0034](decisions/0034-two-gateways-behind-a-proxy-v1.md)) | Nobody reaches the gateways. A large installation uses the cloud's load balancer instead |
| `gateway` | Go | 8090, inside the network | Serve requests to models | At least two copies run, so losing one only breaks its open streams |
| `ingester` | Go | 8091, inside the network | Move usage and traces from Redis to Postgres, and add usage that only a gateway's journal still has ([ADR 0039](decisions/0039-what-happens-after-lost-records-v1.md)) | Requests continue; the dashboard is late, then catches up |
| `control-plane` | Python | 8000 | Own all settings and the console's API | Requests continue on the last settings; nothing can be edited |
| `eval-runner` | Python | 8400, inside the network | Ask the questions of a data set through the gateway, and score the answers ([ADR 0066](decisions/0066-evaluations-v1.md)) | Comparisons wait, and go on where they stopped |
| `embedder` | Python | 8300, inside the network | Two small models on our own CPU: one turns a text into a vector, one judges whether two questions ask the same | Only questions in the same words are found in the cache. Searches in documents fail, and new documents wait. Requests to models continue |
| `mcp-gateway` | Go | 8100, inside the network | One door for all tools: MCP servers, web services as tools, and search in documents ([ADR 0053](decisions/0053-tool-servers-v1.md)) | Tool calls fail; requests to models continue |
| `agent-runtime` | Python | 8200, inside the network | Run agents, serve the support chat, read documents and search in them | Agents, the chat and searches stop; requests to models continue |
| `portal` | TypeScript | 3000 | The console for employees; separately, the support chat for customers | No screens; the APIs continue |
| `mock-provider` | Go | 8900 | Predictable fake provider for tests and load tests | Test use only, never in a real team's virtual model |
| `mock-login` | Python | 8901 | Pretend login service with the addresses of Supabase Auth that we use | Test use only |

Local Postgres is on 5433 and Redis on 6380, so they do not clash with a Postgres already using 5432.

## Where the files are

```
gateway/                 Go module for everything live traffic passes through
  cmd/                   one small start-up program per service: gateway, mcpgateway, ingester, mockprovider
  internal/              the work itself, one folder per job (listed under "Gateway modules")
platform/                Python workspace
  services/              control_plane, eval_runner, embedder, agent_runtime
  packages/              code the services share: common
portal/                  Next.js: the console for employees and the support chat for customers
contracts/               API and event formats, agreed between services
tests/                   tests that cross services: contract, privacy, chaos, load, mutation, and their data sets
infra/                   database start-up, proxy, Kubernetes and deployment files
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
  G->>G: Fill in the saved prompt, hide personal data, check topics
  G->>G: Choose the models, run the policies
  G->>R: One script: rate limit + all limits and budgets
  R-->>G: Allowed, or the reason for a 429
  G->>E: The same words? Then the same meaning? (if it may be shared)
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
| Redis admission script | 100 ms, asked up to five times while the answer is only late | Degraded mode, at once after a clear error or when nobody got an answer in time: keep serving with limits counted in memory and a small spending allowance ([ADR 0019](decisions/0019-redis-outage-v1.md)) |
| Cache, with the two small models | 100 ms together, can be [chosen](../gateway/internal/startup/README.md#settings) | Treated as a miss |
| A check that asks a model or a program, if a policy has one | 5 s, all of them at the same time | The policy says it: refuse, or let it pass and write that down |
| Provider | 2 s to connect, 10 s to first token, 60 s for one attempt | Next candidate |
| All attempts together | None begins later than 30 s after the request arrived | 503 with `Retry-After`. So nobody waits longer than 90 s |

The gateway always asks the provider for a stream, also when the caller wants the whole answer: only a stream shows early that a provider is alive ([ADR 0029](decisions/0029-whole-answers-from-streams-v1.md)).

These are cut-offs for a bad moment, not normal times. In normal running, everything we add together must stay under 50 ms for 95% of requests.

## Gateway modules

Rules are pure functions. Anything that talks to the network sits behind an interface.

```
gateway/
  cmd/gateway, cmd/ingester, cmd/mcpgateway, cmd/mockprovider     start-up and wiring only
  internal/
    api/          addresses, headers, SSE writing, test hooks
    chat/         the shapes of requests, answers, stream pieces and errors
    anthropic/    Anthropic's format, in both directions
    responses/    OpenAI's newer Responses format
    tasks/        what is not a chat: embeddings, reranking, moderation
    pipeline/     the ordered steps of one request, its bill and its trace
    auth/         key and pass checks, role lookup
    config/       settings snapshot, refresh, and copies for a start without the control plane
    sealed/       encryption of these copies
    shared/       what gateways hear through Redis: new settings, broken models
    routing/      candidate ordering: cheapest, fastest, best quality, weighted, fixed order
    resilience/   retry, backoff, fallback, circuit breaker
    providers/    Provider interface, OpenAI-format and Anthropic adapters, per-provider differences
    limits/       requests per minute, budgets and limits, counted by two scripts in Redis
    journal/      a copy of all usage on the gateway's own disk
    records/      the shapes of usage records and traces
    telemetry/    sends the traces to Redis, from a bounded buffer
    ingester/     moves usage and traces from Redis into the databases
    guardrails/   personal data, the checks of policies, topics, JSON-schema validation and repair
    cache/        which questions may share an answer, the search, the two small models
    prompts/      puts a saved prompt in front of a request
    tools/        the gateway for tools: MCP servers, virtual ones, web services, documents, sign-in per person
    overload/     concurrency limits
    startup/      reads the environment, connects the parts, stops them in order
    mockprovider/ the pretend provider for tests
    memoryguard/  ends a test that uses too much memory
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
pipeline. The checks of a [policy](#guardrails-and-policies) share one shape. What always holds (personal data, topics, format) is a function of its own for each.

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

A virtual model holds an ordered list of candidate models and one strategy.

| Strategy | Order |
|---|---|
| Cheapest | Lowest expected ₹ for this request, from the price table |
| Fastest | Lowest recent time to first token. One request in twenty goes to a model whose speed is not known yet |
| Best quality | Highest quality score, from our eval runs or set by an admin |
| Weighted | Random by weight, stable per session; used for A/B tests |
| Fixed order | As the team has written them down |

A request can name a virtual model, a model, or neither. A model that is named is asked first, and the team's default virtual model follows if it fails
([ADR 0032](decisions/0032-named-model-has-a-fallback-v1.md)). A name that nobody has, such as `auto`, means the default virtual model.

Candidates that cannot serve the request are removed first: no tool support when `tools` is present, too small a
context window, an open breaker, a used-up limit about this model or its provider account, or a [data level](decisions/0047-data-levels-v1.md) that the model may not get. If the level leaves none, the request is refused.

A virtual model can say more about each of its models: how often it is tried, how long the first word may take, settings, headers, and for which callers it is ([ADR 0046](decisions/0046-rules-of-routes-v1.md)).
`/v1/explain` tells where a request would go and why, without asking a model ([ADR 0048](decisions/0048-explain-v1.md)).

**Other formats and other questions take the same steps.** The gateway also understands [Anthropic's format](decisions/0043-anthropics-format-v2.md) and OpenAI's [Responses](decisions/0044-openais-responses-format-v1.md). Embeddings, reranking and moderation have
[addresses of their own](decisions/0045-models-that-do-not-chat-v1.md), and so have other [web services](decisions/0049-web-services-v1.md) of the company, such as speech.

| Failure | Action |
|---|---|
| Connection error, 5xx | One retry on the same model after a random 100 to 300 ms, then the next candidate |
| Any timeout | Next candidate immediately. The caller has waited enough, and the model would probably be slow again |
| 429 | Next candidate immediately; that model rests for the provider's `Retry-After`, 5 minutes at most. It does not count as a failure |
| Other 4xx | Next candidate only if the fault is ours, such as a bad provider key. The caller's own mistakes are returned as they are. The words count as well as the status: Gemini answers a wrong key with 400 ([ADR 0030](decisions/0030-judging-provider-failures-v1.md)) |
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
provider away from other teams. See [ADR 0008](decisions/0008-circuit-breaker-and-chaos-v1.md).

### Budgets and limits

One Redis script does both checks in one round trip, so two simultaneous requests cannot both take the last slot. The
real cost replaces the estimate afterwards. Money is a whole number of micro-rupees (₹1 = 1,000,000), because one short
request can cost less than one paisa. See [ADR 0006](decisions/0006-money-and-budgets-v1.md).

Besides the budget of a team there are limits for persons, applications, models, provider accounts and the whole company, in rupees, tokens or requests. A request must fit into all of them. At 75, 90, 95 and 100 percent
there is an alert, in the console and in the channels that a team has added ([ADR 0052](decisions/0052-limits-and-alerts-v1.md)). A limit about a model or an account that is used up does not refuse the request: the next model of the route answers ([ADR 0073](decisions/0073-limits-for-provider-accounts-v1.md)).

### Overload and fairness

- Each gateway accepts a fixed number of requests at once: 500 on 2 cores, [measured](../tests/load/README.md). Beyond that it answers 503 with `Retry-After` immediately,
  because a quick refusal is better than a timeout for everyone.
- Each team may use at most a share of that number, so one team's runaway loop cannot starve the other 39.
- Live requests go first. Comparisons get at most a quarter of the places, and only the first 80 percent of each limit.
- Each provider model has its own limit, so one slow provider cannot hold every slot.
- When a caller disconnects, the provider call is cancelled and only the tokens used are charged.
- During a deployment a gateway first says that it is not ready, waits five seconds for the proxy to notice, finishes its open streams, then exits.

### Semantic cache

The cache is off until a team turns it on; only teams made by the test hook start with it on. It works in two steps:

1. **The same words**, apart from politeness, get the same answer. That needs no model.
2. **Other words** get it only if a second small model, the judge, is at least 90% sure that each question follows from the other. Being alike is not enough: "Is it vegetarian?" and "Is it not vegetarian?" are 0.99 alike.

Before that, all of these must be exactly the same: the team, the virtual model or model, how sensitive the request is, the team's policies, everything before the last question, the settings of the request, and every word with a digit in it.
So order 1042 and order 1043 never meet.

Never kept or served: requests of agents, requests with tools, a temperature above 0.3, virtual models that are marked as personal, anything in which personal data was found, chaos requests, comparisons, and answers that were cut off or failed.
See [ADR 0009](decisions/0009-semantic-cache-safety-v1.md) and [ADR 0064](decisions/0064-a-judge-for-the-cache-v1.md).

### Guardrails and policies

Personal data is hidden before the cache, the provider and the trace, so none of them ever holds the raw value. The caller gets
the original values back in the answer. When a request needs both streaming and a JSON schema, the gateway collects the
answer, validates it, and only then streams it; a partly sent answer cannot be repaired.

These always hold. Everything else is up to **policies**: a group of checks (secrets, own words, attempts to change the instructions, code, links and more), at which places it runs, and for whom. The places are the question, the answer, what a tool gets,
what it gives back, and passages from documents. All policies that apply must be content, so no team can weaken a rule of the company. A streamed answer is checked sentence by sentence, before each one leaves.
A policy can first only watch. See [ADR 0050](decisions/0050-guardrail-groups-and-policies-v1.md) and [ADR 0051](decisions/0051-checks-that-ask-somebody-v1.md).

### Prompts and evals

A version of a prompt never changes, and a label such as `production` points to one version. Moving `production` needs a second person. The gateways have the newest versions in memory and put the text in front of the request, so a prompt costs no
question to a database ([ADR 0065](decisions/0065-saved-prompts-v1.md)).

A comparison asks every question of a data set with up to four versions and four models. The eval runner asks through the gateway, in the name of whoever started it: their access, all guardrails and the real costs count, and live requests go first
([ADR 0066](decisions/0066-evaluations-v1.md)).

### Settings refresh

The gateway loads a full snapshot at start and keeps it in memory. **The database gives all settings one version**, which changes with every change to any of them ([ADR 0031](decisions/0031-one-settings-version-v1.md)).
A gateway only ever asks "is there something newer than what I have?", and does so

- when Redis says so. The control plane looks at the version twice a second and sends a message
- every 10 seconds, in case a message was missed
- when a caller brings a key it does not know, before that key is refused. So a key works in the same second it is created. If the question fails, the answer is 503 and never "wrong key"

For a start while the control plane is down, there is a copy in Redis and one on each gateway's disk. Both are sealed, so that nobody can read them or add a key
([ADR 0033](decisions/0033-copies-of-the-settings-v1.md)). See also [ADR 0012](decisions/0012-settings-refresh-v1.md).

### One way to manage everything

Everything a team can use is a **thing** with one owner and one access list. Models sit in a provider account, tools in an MCP server, documents in a knowledge base: access to the box gives what is in it.
A virtual model, a virtual MCP server or a combined knowledge base is a team's own mix under one name.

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
See [ADR 0041](decisions/0041-one-way-to-give-access-v2.md).

### Models and tools of a team

A team adds an account at a provider, or a server of its own, in the console. A second person approves the address. Its models then take the same way as all others ([ADR 0042](decisions/0042-provider-accounts-v2.md)).
Tools have a gateway of their own, so that a slow tool never takes the place of a question to a model ([ADR 0011](decisions/0011-custom-models-and-mcp-v2.md)). It is the same program code, so access, data levels, policies, limits and traces are the same.

- **An MCP server** is registered by a team, or made from the OpenAPI document of an ordinary web service ([ADR 0054](decisions/0054-web-services-as-tools-v1.md)). Every tool begins switched off. A second person approves the server together with exactly the tools that are switched on, and the approval ends when the server describes one of them differently.
- **A virtual MCP server** is a team's own choice of tools under one address.
- **Some servers know persons.** There, everybody signs in once with their own account, and a call goes out with the token of whoever asks ([ADR 0055](decisions/0055-sign-in-per-person-v1.md)).
- **Some calls need a person**, because the tool is marked so or a rule says so, such as "`amount` over 500". The approval is for exactly these values, once, within a day. Nobody approves their own ([ADR 0056](decisions/0056-approval-of-calls-v1.md)).

### Agents and knowledge

**A document** gets versions, and each counts only after a second person has approved it. A search looks for meaning and for words. For programs, a knowledge base is an MCP server with the one tool `search`, so everything that is said about tools counts
for it too ([ADR 0057](decisions/0057-knowledge-for-the-company-v1.md)).

**An agent** is an application that thinks: instructions, a model, and a list of tools, documents and other agents, saved as a version. It has no key. For each run it gets a pass that lasts five minutes and names the agent and the person it works for. It may do
only what both may do ([ADR 0059](decisions/0059-agents-are-applications-v1.md)). One shared runtime runs them all, and asks models and tools through the same gateways as everybody else.

**The refund agent** serves customers. The model only fills in a form: order, items, problem. The amount comes from the order, the customer from their pass, and rules in code decide ([ADR 0067](decisions/0067-refunds-for-customers-v1.md)):

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as Agent runtime
  participant G as Gateways
  participant M as Manager in the console
  C->>A: My biryani arrived cold
  A->>G: Ask the model
  G-->>A: Read the orders of this customer
  A->>A: Reads them, with the id from the pass
  A->>G: Ask the model, with the orders
  G-->>A: Refund these items: cold
  A->>A: The rules: ₹740 is above the ₹500 for one order
  A-->>C: A colleague has to look at it
  M->>A: Approves it
  A-->>C: The refund is on its way
```

The database checks the most important rules once more, so a mistake in our code is not enough to pay too much.

## Console pages

For employees only. The customer chat is not one of them ([ADR 0027](decisions/0027-customers-and-employees-v2.md)). Models, tools, knowledge, guardrails, prompts and agents have the same
page for one thing, with the same tab for access. The refund limits of a team are on the Platform team's page about it.

| Group | Page | Purpose |
|---|---|---|
| All teams | Teams and budget caps, System health | Only in the Platform team, which is the team of the administrators |
| Home | Overview | Requests, errors, spend and speed of the team |
| | Gateway docs | The hot path with the state of each step and where to manage it; code, addresses, headers, refusals |
| | Change requests | What waits for a second person |
| Models | Playground | Send a request, and get the same one as code |
| | Models, Virtual models | Models and prices; strategy, order and rules of a virtual model. Each has its usage, and code to copy |
| | Provider accounts | Accounts of the team, with their models and a connection test |
| MCP and tools | MCP servers | Servers and web services, known servers to choose from, try a tool |
| | Virtual MCP servers | A choice of tools under one address |
| | Tool approvals | Calls of tools and refunds that wait for a person, and the rules for them |
| Knowledge (RAG) | Knowledge bases | Documents, their versions, try a search |
| Agents and prompts | Agents, Skills | Versions, talk to one, its runs step by step; instructions that several agents share |
| | Prompts, Evaluations | Versions, differences, releases; data sets and comparisons |
| Controls | Guardrails | Groups of checks, and the policies that say where they run |
| | Budgets and rate limits | Budgets, limits, alerts, and where they are sent |
| | Cache | On or off, and how long |
| Observability | Analytics, Request traces, Audit log | What it cost and who used it; every request with its steps; who changed what |
| Access | Applications and API keys | Applications with their owner; a key is shown once |
| | Users and roles | Add a person, pick a role, make custom roles |
| | My access | What I may use, why and until when. Ask for more |
| | Unused access | What was given by name more than a month ago, and nobody has used for a month |
| Settings | Data retention | How many days texts are kept |
| | Settings as code | Take everything out, change it, check it, apply it |

The names are those that other gateways use ([ADR 0070](decisions/0070-usual-names-v1.md)). Each page explains itself in a few steps under "How it works". In the Platform team, a page also says what can be set
there for all teams.

## Who may do what

Every employee, application and agent has **one role in a team**. Customers have none. The role says what they may do. What they may do it with is in the [access lists](#one-way-to-manage-everything).

| Default role | In short |
|---|---|
| Viewer | Look, and use what they are given |
| Developer | Build and test |
| Manager | Release, decide customers' refunds, set budgets within the cap |
| Admin | Also manage people, applications, keys, roles and access |

Custom roles can be made in the console. The built-in **Platform team** uses the same four roles and runs providers and all teams.
It sets each team's budget cap. An employee cannot approve their own request, such as a bigger cap. Details: [ADR 0015](decisions/0015-roles-and-permissions-v2.md).

These callers are kept apart ([ADR 0024](decisions/0024-identities-and-audit-v2.md)):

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
within a second normally and ten at most. A pass is signed with a key that only the control plane and the gateways have, and the role of this moment counts, not the one from when the pass was made. Details: [ADR 0025](decisions/0025-fast-access-checks-v1.md).

## Records we keep

| Record | Answers |
|---|---|
| Trace | What happened to this request? |
| Usage | Who spent what? |
| Audit | Who changed or approved what? |
| Service log | Why did our code fail? |

The audit log can only be added to, and an entry is saved together with the change it describes. One id joins the records, and none ever holds a key or unredacted personal data. Details:
[ADR 0026](decisions/0026-logging-and-tracking-v1.md).

## Security

- API keys are stored as SHA-256 hashes and shown once. They are long random values, so a slow password hash adds nothing.
- A key works only for the uses it was made for, such as LLM requests or spend reports, and if the team wants it, only from chosen networks. It can be renewed without a pause ([ADR 0061](decisions/0061-safer-keys-v1.md)).
- Each service has its own database user, and the database itself keeps teams apart ([how](database-v5.md#keeping-teams-apart)).
- Provider and tool credentials are encrypted with AES-GCM; the encryption key exists only in the environment. Only a gateway opens them.
- A team chooses how long its texts are kept, seven days at most. A text that is not wanted never leaves the gateway ([ADR 0060](decisions/0060-what-is-kept-v1.md)).
- Custom model and MCP addresses are checked against private and cloud-metadata network ranges when saved and when
  connecting. Local addresses need an explicit development flag.
- People sign in through Supabase Auth, on the console's server side, so page scripts cannot read the session. The control
  plane checks every token and then looks up the user's roles in our own database. Whoever signs out ends the session here too, so a stolen copy of it stops at once.
- Every address of the control plane names the right that it needs. If one names none, the service does not start.
- Evaluators get an ordinary account with the Viewer role in the Platform team.
- The test hooks can create teams without a login, as the contract requires. The gateway receives them and the control plane creates the team.
  They are off by default, and limited while on ([ADR 0028](decisions/0028-test-hooks-v1.md)).
- The control plane's internal addresses are on a port that is never published. Each service has its own token and a list of what it may call.

## Scale and failure

Targets, the capacity plan, behaviour in each outage and what breaks first at 10 times the traffic are in
[operations](operations-v4.md).

## Glossary

**Hot path.** Everything that runs while a caller is waiting for an answer. It is close to the idea of a "main
thread", with one difference: the gateway serves many requests at once, and each request has its own hot path. It is
a rule about waiting, not about threads. If a step is not needed to produce the answer, it does not belong there.

**Data plane and control plane.** The data plane carries live traffic: that is the gateway. The control plane holds
the settings: teams, keys, budgets, virtual models, prompts. The console talks to the control plane, and the control plane
tells the gateway what changed. If the control plane goes down, live traffic keeps flowing.

**Trace.** The record of one request: who called, which providers were tried, which one answered, tokens, rupees,
time taken, cache result and guardrail actions.

**Ingester.** A background worker that takes usage and traces from a queue and writes them to the database in batches. It
exists so that the gateway never waits for a database write.

**PII redaction.** PII is personally identifiable information. Before a prompt leaves Tomato, a phone number such as
`98765 43210` becomes `[PHONE_1]`. The provider and our logs see only the placeholder.

**Provider, model, custom model.** A provider is a company or server that answers requests, such as Groq. A model is
one thing it offers. A custom model is any OpenAI-compatible endpoint an admin adds, such as a self-hosted one.

**Virtual model.** Called `route` in the API and in the code. A name such as `auto` or `support-chat` that stands for an ordered list of real models and a
rule for picking between them. TrueFoundry calls these virtual models.

**Fallback.** Trying the next model when one fails.

**Circuit breaker.** A switch per provider model. After repeated failures it opens, and requests skip that model
immediately instead of waiting for it to fail again. After a pause it lets a few test requests through and closes if
they succeed.

**Semantic cache.** Reuses an earlier answer when a new question means the same thing, not only when it is
letter-for-letter identical. Meaning is compared with embeddings.

**Embedding.** A list of numbers that represents the meaning of a text. Similar meanings give similar lists. It cannot tell whether two questions ask the same; for that there is the **judge**, a second small model.

**Guardrail.** A check on what goes in or comes out: redaction, blocked topics, output format. A **policy** says where a group of them runs, and for whom.

**Data level.** How sensitive a request is: public, internal, confidential or restricted. A model only gets what its account is allowed to get.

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
