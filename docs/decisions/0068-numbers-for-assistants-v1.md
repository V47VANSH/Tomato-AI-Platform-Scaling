# 0068. Our own tool server is one more address of the tool gateway

- **Version:** 1
- **Status:** Accepted

It builds what [0025](0025-fast-access-checks-v1.md) decided about the report key.

## Context

An employee wants to ask their own assistant "which team spent the most yesterday?". [0025](0025-fast-access-checks-v1.md) says who may: a report key opens the platform's own MCP server, and nothing else. Open was where this server runs, which tools it has, and how an answer reads.

## Decision

**It is the address `/mcp/tomato` of the tool gateway.** No new service. The limit of 30 requests a minute, the policies of the team and the traces hold for it as for every other tool. Nobody else can give a tool server this name.

**Two tools, one form:**

| Tool | Says |
|---|---|
| `spend_and_usage` | Money from the ledger, tokens, requests, answers from the cache |
| `delay_and_errors` | How long answers took, how many failed, how often another provider helped |

| Field | Can be |
|---|---|
| `from`, `to` | A date, "today" or "yesterday". Days of India, at most 92 |
| `by` | team, model, day, application, agent or person |
| `team` | The name of one team |

**The control plane answers, with the queries of the console.** The tool gateway hands on the key itself. The control plane looks up whose it is, reads their role again, and opens the same view with the same row rules as if they had opened the page. A key of the Platform team covers all teams.

**The answer names what it covers:** both days, and how many lines were left out. A model that asked for the wrong day can notice it. A question that makes no sense gets a sentence that says what to change.

**Every role can make a report key** in the console, on the page of the keys. Its owner can revoke it.

## Alternatives considered

- **A service of its own.** It would need its own check of keys, its own limits and traces, and memory on a small server.
- **Let the model write SQL.** It could answer more. It would also be a door to the database whose lock is a language model.
- **One tool for each question,** such as "most expensive team". A model chooses worse among many, and each new question needs new code.
- **Let the tool gateway say who is asking.** Then one mistake there shows everybody's numbers. With the key itself it can only ask for somebody who really called.

## Consequences

- The numbers are those of the console, also in what they leave out: spending by application, agent and person comes from the traces and not from the ledger.
- "Today" is not over. Whoever compares it with yesterday compares a part with a whole.
- A sentence of the assistant can still be wrong. The numbers are under its words, and the console shows the same ones.
