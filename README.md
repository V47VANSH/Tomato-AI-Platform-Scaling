# Tomato AI Platform

One OpenAI-compatible gateway that all of Tomato's product teams use to reach LLM providers, and a
management console to control and watch it.

Tomato has 40 product teams calling five LLM providers directly. The bill is unpredictable, one provider
outage took customer support down for three hours, nobody knows which prompt version is live, and customer
phone numbers leak into logs. This platform puts one controlled door in front of every provider.

> **It is online, all at one address.** [Console](https://tomato.vanshbansal.in) · [Support chat](https://tomato.vanshbansal.in/support) · API: `https://tomato.vanshbansal.in/v1`.
> [How to try it](#try-the-live-platform) · [Find something quickly](#find-something-quickly) · [Charts: how it grows](#how-it-grows-and-what-breaks-first)
>
> Teams get keys, budgets, guardrails and routes in the console, try models
> in its playground, and see what every request did and cost. One command starts all of it, with a mock LLM provider.
> A refund agent talks to customers in a support chat. [Every kind of test](tests/results/summary.md) passes, on one PC and with mock providers.

## Try the live platform

The [console](https://tomato.vanshbansal.in) opens without an account of your own. Its first page has three ways in:

- **Talk to the refund agent**: be a customer whose order went wrong.
- **Run the whole platform**: caps, guardrails, routes and refund limits for all teams.
- **Work in one team**: agents, prompts, keys, budgets and traces.

**See a change reach a customer:** as the platform, open "Teams and budget caps", then "Refunds" of Customer Support, and set the limit for one order to ₹100. Now a missing dessert for ₹180 is no longer refunded at once: it waits under "Tool approvals" of Customer Support, and the requests of that chat are under "Request traces".

Teams marked "example" are invented. Why the buttons are safe is in [decision 71](docs/decisions/0071-visitors-v2.md).

The gateway needs a key. This makes a test team with one, and asks a question. Every setting of the team can be left out:

```
curl -X POST https://tomato.vanshbansal.in/api/eval/team -H "Content-Type: application/json" \
  -d '{"rpm": 20, "budget_inr": 5, "blocked_topics": ["politics"]}'

curl https://tomato.vanshbansal.in/v1/chat/completions -H "Authorization: Bearer tmt_..." -H "Content-Type: application/json" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "What is the capital of France?"}]}'
```

- `"stream": true` and `tools` work as with OpenAI. The official SDK works with `base_url="https://tomato.vanshbansal.in/v1"`. `tomato-api.vanshbansal.in` is the same API under a name of its own.
- `GET /api/eval/providers` names the providers. With the header `X-Tomato-Chaos: fail-provider=groq` that one fails for this request, and another one answers.
- The answer's headers say what happened: `X-Tomato-Provider`, `X-Tomato-Cache`, `X-Tomato-Fallback-Count` and `Server-Timing`.

It runs on one server with 8 cores, from [the same Compose file](compose.yaml) as on a PC, with [a few changes for a server](infra/server/compose.yaml).

## What is in it

| Part | What it does |
|---|---|
| **Gateway** | OpenAI-compatible API with routing, fallback, budgets, caching and guardrails |
| **Console** | Internal web portal for teams, keys, budgets, models, routes, prompts, evals, traces and MCP servers |
| **Trace pipeline** | Records every request without slowing it down |
| **Eval runner** | Compares prompt versions and models on accuracy, latency and cost |
| **MCP gateway** | Registers MCP tool servers and controls which team may use which tool |
| **Support chat** | Where customers talk to the refund agent. Separate from the console, which is for employees |
| **Agent runtime** | Runs agents that teams set up in the console, with their own documents and tools. A refund agent is the first |

## Find something quickly

| You are looking for | In the console | In the repository |
|---|---|---|
| Routing, fallback, circuit breaker | "Virtual models" | [gateway/internal/routing](gateway/internal/routing/README.md), [resilience](gateway/internal/resilience/README.md) |
| Budgets and limits, for a team, person, application, model or provider account | "Budgets and rate limits", and the page of each account under "Provider accounts" | [gateway/internal/limits](gateway/internal/limits/README.md), [decision 52](docs/decisions/0052-limits-and-alerts-v1.md), [73](docs/decisions/0073-limits-for-provider-accounts-v1.md) |
| Personal data and blocked topics | "Guardrails" | [gateway/internal/guardrails](gateway/internal/guardrails/README.md), [privacy tests](tests/privacy/README.md) |
| Tools (MCP), and approval by a person | "MCP servers", "Tool approvals" | [gateway/internal/tools](gateway/internal/tools/README.md), [decision 53](docs/decisions/0053-tool-servers-v1.md) |
| The refund agent | [Support chat](https://tomato.vanshbansal.in/support) | [platform/services/agent_runtime](platform/services/agent_runtime/README.md) |
| How speed was measured | "Analytics" | [tests/load](tests/load/README.md), [every run with its samples](tests/load/runs/README.md) |
| Kubernetes and autoscaling | | [infra/kubernetes](infra/kubernetes/README.md), [its test](tests/kubernetes/README.md) |
| How a change reaches the server | | [.github/workflows](.github/workflows), [infra/server](infra/server/README.md) |
| Why something is as it is | | [Decisions](docs/decisions/README.md) |

## How fast it is

| Streams at once | Delay we add, p95 | |
|---|---|---|
| **50, for a minute, through the proxy and two gateways** | **5.7 ms** | The goal is less than 50 ms |
| 500, the same way | 6 to 12 ms in six runs | The gateways use a third of their CPU |
| 500 answers of 20 seconds, one gateway | 4 ms | As many as we expect on all gateways together at the launch, and half as many again |
| 50, all with new questions that the cache has to compare | 37 ms | The dearest thing that we do before a request |
| 2,000, through the proxy and two gateways | 34 to 46 ms in three runs | More than two gateways accept. Almost half are told at once to come back in a second, and no accepted answer broke |

Every request was checked against limits and budgets, searched for personal data and recorded. Everything above the fixed time of the mock provider counts as our delay. All ran on one PC, with every part limited to the cores planned for the launch. Method, limits and trade-offs: [load tests](tests/load/README.md).
All numbers, with commit and machine: [results](tests/load/results.md).

## How it grows, and what breaks first

A program draws these charts [from kept test runs](docs/scaling-v1.md#see-for-yourself). All of them with explanations: [how it grows](docs/scaling-v1.md).

**Kubernetes adds gateways when callers come, and takes them away again.** 1,000 callers came: from 2 gateways to 8 and back, none of 430,847 answers was lost, a limit of 100 a minute stayed exactly 100, and the ledger has every answer once. ([files](infra/kubernetes/README.md), [test](tests/kubernetes/README.md))

![Callers, gateways that are ready, answers a second and added delay over time](docs/charts/autoscaling.svg)

**The providers' quota breaks first, then the disk for traces.** Our own code comes later.

![How many times the traffic of the launch each part can carry](docs/charts/what-breaks-first.svg)

**When too many callers come, a gateway refuses some at once, so that the others stay fast.**

![Answers a second, delay, CPU and refusals for 50 to 2,000 callers at once](docs/charts/growth.svg)

## What is proven

| Promise | How we know |
|---|---|
| A budget holds, also for 50 requests at once through two gateways | [Contract tests](tests/contract/README.md) |
| No phone number, email, Aadhaar or PAN number reaches a provider, a trace or a log | [Privacy tests](tests/privacy/README.md) search what the mock provider received, every file on every disk, and all logs |
| Nobody sees or changes more than their role allows, and one team never sees another | Eight roles at every address of the console, [230 of them](platform/services/control_plane/tests/integration/database/who-may-do-what.md): what each may do is written by hand and compared with what the control plane answers |
| Every change in the console names who made it | A [test](platform/services/control_plane/tests/integration/database/test_every_change_is_recorded.py) uses each address that changes something, and looks for its line in the audit log |
| Every answer is billed exactly once, whichever service stops, and even if Redis forgets everything | [Chaos tests](tests/chaos/README.md): the count of the callers is compared with the ledger |
| The tests would notice a mistake | [Mutation tests](tests/mutation/README.md) break the code in more than 4,500 small ways |

## Where to read

| Document | Answers |
|---|---|
| [Product](docs/product-v3.md) | Who uses each part, how the demo runs, and what must be true at the end |
| [Architecture](docs/architecture-v7.md) | The services, the files, one request step by step, and a glossary |
| [Database](docs/database-v5.md) | Every table and why it exists |
| [How it grows](docs/scaling-v1.md) | Charts: how far it goes, how gateways are added, and what breaks first |
| [Operations](docs/operations-v5.md) | Targets, capacity, metrics, and what happens in each outage |
| [Decisions](docs/decisions/README.md) | Every design choice, its alternatives and its cost |
| [Smaller choices](docs/decisions/smaller-choices.md) | Every choice made while building, with its reason |
| [Testing](tests/README.md) | How correctness, resilience and speed are proven |
| [Test results](tests/results/summary.md) and [load runs](tests/load/runs/README.md) | The complete output behind our claims |
| [Contracts](contracts/README.md) | The exact API and event formats |
| [Contributing](CONTRIBUTING.md) | Tools, commands and code rules |

The documents in [docs](docs/README.md) are versioned and nearly frozen: each change needs a written reason
([rules](CONTRIBUTING.md#the-documents-are-nearly-frozen), [change log](docs/CHANGELOG.md)).

## Repository layout

```
gateway/     Go: the gateway, the MCP gateway, the trace ingester and the mock provider
platform/    Python: control plane, eval runner, embedder, agent runtime
portal/      TypeScript: the Next.js console
contracts/   API and event formats shared by all services
infra/       Files for the databases, the proxy, one server, and Kubernetes
scripts/     Small checks and helpers in Python
tests/       Tests that cross service boundaries: contract, chaos, load, Kubernetes
docs/        Versioned design documents, decisions, archive and change log
```

## Run it

Needs Docker Desktop.

```
cp .env.example .env
docker compose up -d --wait
```

This starts everything built so far, creates the tables, and waits until all of it is healthy.

| Address | What |
|---|---|
| `http://localhost:3000` | **The console**. [How to get in](#open-the-console) |
| `http://localhost:3000/support` | **The support chat**, after [one command](#talk-to-the-refund-agent) |
| `http://localhost:8090/v1` | **The gateway**, in OpenAI's format |
| `http://localhost:8000/health` | Control plane |
| `http://localhost:8900/v1` | [Mock provider](gateway/internal/mockprovider/README.md), a pretend LLM provider in OpenAI's format |
| `localhost:5433`, `localhost:6380` | Postgres with pgvector, holding the main and telemetry databases, and Redis |

### Open the console

Employees sign in with Supabase. To look around without an account there, start everything with a pretend login service beside it:

```
docker compose --env-file .env --env-file tests/pretend-login.env up -d --wait
```

Then open `http://localhost:3000`. The email address and the password of the first admin are in [tests/pretend-login.env](tests/pretend-login.env).
With your own Supabase project, fill in its three settings and the address of the first admin in `.env`, and leave the second file out.

### Ask your first question

Create a team and a key in the console, or with these two commands. The key is shown only once:

```
docker compose exec control-plane python -m control_plane.operate create-team support "Customer support"
docker compose exec control-plane python -m control_plane.operate create-key support --application support-chat
```

Then use any program that speaks to OpenAI, with our address and this key:

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8090/v1", api_key="tmt_...")
answer = client.chat.completions.create(model="auto", messages=[{"role": "user", "content": "Hello!"}])
print(answer.choices[0].message.content)
```

See who used and spent how much today:

```
docker compose exec control-plane python -m control_plane.operate report
```

### Talk to the refund agent

Fill in `TOMATO_SUPPORT_KEY` and `TOMATO_AGENT_RUNTIME_TOKEN` in `.env` ([how](.env.example)), and prepare the team, its refund policy and its agent:

```
docker compose exec control-plane python -m control_plane.operate prepare-support
```

Then open `http://localhost:3000/support`, choose an invented customer, and write that something was missing. Up to ₹500 the agent pays at once. More waits for a person under "Approvals" of the team.

Real answers need a free key of at least one provider in `.env`: Groq, Gemini or OpenRouter. The more of them, the more can fail without anybody noticing.
Without any, [the contract tests](tests/contract/README.md#run-them) show the gateway with pretend providers.

`python scripts/check_databases.py` confirms the layout of the databases. All other commands: [contributing](CONTRIBUTING.md#commands).
