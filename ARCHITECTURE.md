# Architecture

The short version, on one page: the parts, the way of a request, the data model, and what each choice costs.
The complete one is in [docs/architecture](docs/architecture-v7.md), [docs/database](docs/database-v5.md) and [74 decision records](docs/decisions/README.md).

## The parts

A caller waits only for the **gateway**. Everything else prepares its settings before the request, or processes its records after it.

```mermaid
flowchart LR
  Apps[40 product teams<br/>any OpenAI SDK] -->|/v1/chat/completions| PX[Proxy]
  Cust[Customers] --> Chat[Support chat] --> Agent[Refund agent<br/>agent runtime]
  Agent --> GW
  PX --> GW

  subgraph Hot path
    GW[Gateway, Go<br/>two or more copies] --> R[(Redis<br/>limits, budgets)]
    GW --> C[(Postgres + pgvector<br/>semantic cache)]
    GW --> EMB[Embedder<br/>two small models]
  end

  GW --> P1[Groq]
  GW --> P2[DeepSeek]
  GW --> P3[Gemini]
  GW --> P4[OpenRouter, and<br/>accounts of teams]

  GW -->|after the answer:<br/>usage and trace| Q[(Redis Streams)] --> ING[Ingester] --> T[(Traces)]
  ING --> L[(Ledger)]
  GW -.->|a copy of the usage| J[(Journal on disk)]

  People[Employees] --> UI[Console, Next.js] --> CP[Control plane, Python] --> D[(Postgres<br/>settings, audit log)]
  CP -->|snapshot of the settings,<br/>within a second| GW
  EV[Eval runner] --> GW
  Agent --> MCP[MCP gateway, Go] --> Tools[Tool servers]
```

| Service | Does | If it stops |
|---|---|---|
| **Gateway** (Go) | Keys, guardrails, limits, cache, routing, streaming | The other copy goes on. Only its open streams break |
| **Control plane** (Python) | All settings, roles, approvals, the console's API | Requests continue with the last settings |
| **Ingester** (Go) | Writes usage and traces from the queue to Postgres | Requests continue, the dashboard is late and catches up |
| **Eval runner** (Python) | Compares prompt versions and models through the gateway | Comparisons wait, and go on where they stopped |
| **Embedder** (Python) | Turns texts into vectors, and judges whether two questions ask the same | The cache finds only questions in the same words |
| **MCP gateway** (Go) | One door to all tools, with rights, limits and approvals | Tools fail, models answer |
| **Agent runtime** (Python) | Runs agents, such as the refund agent, and searches in documents | Agents stop, all other traffic continues |
| **Console** (TypeScript) | The pages for employees, and apart from them the support chat for customers | No pages, the APIs work |

These claims are tested by [stopping one service after the other](tests/chaos/README.md) while callers go on.

## The way of a request

1. **API key**: who is asking, for which team, and may they? Looked up in memory.
2. **Guardrails**: personal data becomes placeholders, blocked topics are refused.
3. **Virtual model**: which models could answer, and in which order: cheapest, fastest, best quality, by weight or fixed.
4. **Budgets and rate limits**: one Redis script checks and reserves all of them at once. If not enough is left: 429 with the reason.
5. **Cache**: did the same team ask the same before?
6. **Model**: the candidates one after the other, until one answers. The answer is streamed, with the personal data put back.
7. **Trace and cost**: only after the last byte.

**The hot path ends when the last byte reaches the caller.** The real cost, the trace, the cache entry and shadow requests come after that, so nobody waits for them.
With 50 streams at once all of this adds [5.7 ms at p95](README.md#how-fast-it-is).

**The circuit breaker**, one for each model of each provider:

```mermaid
stateDiagram-v2
  [*] --> Closed
  Closed --> Open: 5 failures in a row,<br/>or half of the last 20 within 30 s
  Open --> HalfOpen: after 30 s
  HalfOpen --> Closed: 3 trials succeed
  HalfOpen --> Open: one trial fails,<br/>the wait doubles, up to 5 min
```

The gateways tell each other when one opens. Failures made with the chaos header count in a breaker of the calling key alone, so a test never takes a provider away from others.

**The cache never answers a different question.** The team, the model, the settings, everything before the last question, and every word with a digit must be exactly the same: order 1042 never gets the answer of order 1043.
Being alike is not enough either: "Is it vegetarian?" and "Is it not vegetarian?" are 0.99 alike. So a second small model must be sure that both ask the same.
Agents, tools, and anything with personal data never use it.

## The data model

Two Postgres databases: one for what the business depends on, one for traces, so that a slow report cannot block keys or money. The main tables, first teams, models and requests:

```mermaid
erDiagram
  teams ||--o{ team_members : has
  users ||--o{ team_members : "with one role each"
  teams ||--o{ applications : owns
  applications ||--o{ api_keys : "asks with"
  teams ||--o{ budgets : "is limited by"
  teams ||--o{ routes : "calls by name"
  routes ||--o{ route_targets : "tries in order"
  route_targets }o--|| models : "is one of"
  providers ||--o{ models : offers
  models ||--o{ model_prices : "costs, with a start date"
  teams ||--o{ usage_ledger : "is billed by"
  api_keys ||--o{ traces : "one per request"
  traces ||--o{ trace_attempts : "each provider tried"
```

Prompts, comparisons, and what the refund agent works with:

```mermaid
erDiagram
  teams ||--o{ prompts : writes
  prompts ||--o{ prompt_versions : "never changed"
  prompts ||--o{ prompt_labels : "production points to a version"
  datasets ||--o{ dataset_items : contains
  datasets ||--o{ eval_runs : "is asked in"
  eval_runs ||--o{ eval_variants : "version x model"
  eval_variants ||--o{ eval_results : scores
  customers ||--o{ orders : places
  orders ||--o{ order_items : contains
  refunds ||--o{ order_items : "at most once each"
```

- **Money** is a whole number of micro-rupees. There are no decimals to round.
- **Keys** are stored as hashes. Credentials of providers are encrypted, and only a gateway opens them.
- **Teams** are kept apart twice: by the program, and by row-level security in the database.
- **Prompt versions** and the **audit log** can only be added to. Promoting a version changes one row, and no deployment is needed.
- **Texts** of requests are kept for seven days at most, always without personal data.

Every table with its columns: [database design](docs/database-v5.md).

## Trade-offs

| We chose | Instead of | It costs | Reason |
|---|---|---|---|
| Go for the gateway, Python for the rest | One language | Two sets of tools | Thousands of open streams are cheap in Go; the AI libraries are in Python ([2](docs/decisions/0002-go-python-typescript-v1.md)) |
| Only Postgres and Redis | Kafka, ClickHouse, Qdrant | The disk for traces is full at about twice the launch traffic | Two systems to run instead of five, and the store can be exchanged ([3](docs/decisions/0003-postgres-and-redis-only-v1.md)) |
| Settings in the memory of each gateway | A database question for each request | A change counts after up to a second, not at once | A request never waits for the settings database ([12](docs/decisions/0012-settings-refresh-v1.md)) |
| Reserve money before, settle after | Only count afterwards | Two Redis calls for each request | 50 requests at once cannot overspend a budget ([6](docs/decisions/0006-money-and-budgets-v1.md)) |
| Go on with small limits when Redis is down | Refuse everything | For that time a limit is less exact | Otherwise we would repeat the outage that we were asked to fix ([19](docs/decisions/0019-redis-outage-v1.md)) |
| A strict cache with a second model as judge | Only a threshold for likeness | Fewer hits | A wrong answer is worse than a slow one ([64](docs/decisions/0064-a-judge-for-the-cache-v1.md)) |
| Rules for personal data inside the gateway | A service or a model | Names and addresses are not found | Fast, and nothing leaves the company ([36](docs/decisions/0036-how-personal-data-is-found-v1.md)) |
| No change of provider after the first word was streamed | Go on with another model | That stream ends with an error | Two models would be mixed in one sentence |
| The rules for refunds are code | The model decides | New kinds of refunds need a release | A customer cannot talk a rule away |

## What breaks first at ten times the traffic

1. **The quota of the providers**, long before our code: more accounts and paid tiers.
2. **The disk for traces**: object storage for texts, ClickHouse for the rest.
3. **The queue for traces**, if the ingester is away for more than about 12 minutes: a larger queue, then Kafka.

The gateways grow from two to eight copies by themselves ([tested on Kubernetes](tests/kubernetes/README.md)). Measurements and charts: [how it grows](docs/scaling-v1.md).
