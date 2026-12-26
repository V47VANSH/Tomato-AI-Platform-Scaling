# 0070. The console uses the names that other gateways use

- **Version:** 1
- **Status:** Accepted

## Context

The console had names of its own: "Routes", "Tools" with "virtual servers" on the same page, "Numbers", "What is kept". Somebody who knew TrueFoundry looked for virtual models and MCP servers, did not find them, and thought that they were missing. Both were there. The list of known MCP servers was there too, behind a button.

## Decision

**A thing has the name that people already know.** The names follow TrueFoundry and the usual words for such products:

| Before | Now |
|---|---|
| Route | Virtual model |
| Tool server | MCP server |
| Virtual server | Virtual MCP server, on a page of its own |
| Numbers, Traces | Analytics, Request traces |
| Budgets and limits | Budgets and rate limits |
| Approvals | Tool approvals |
| What is kept | Data retention |
| Settings as a file | Settings as code |
| People and roles | Users and roles |
| Applications and keys | Applications and API keys |

**The menu is sorted by what one manages:** models, MCP and tools, knowledge, agents and prompts, controls, observability, access, settings.

**Each page explains itself.** "How it works" lists its steps, with links to where they are done. The page of a model or virtual model shows its usage and code to copy.

**The way of a request has a page.** "Gateway docs" shows the hot path in its real order, how each step is set now, and where to manage it. Below it are the addresses, the headers and what each refusal means.

**The Platform team is the place of the administrators.** There is no second console for them. In that team, a page says what can be set there for all teams.

**The API, the settings file and the code keep their words,** `routes` and `tool_servers`. The documents say that a route is a virtual model.

## Alternatives considered

- **Rename the API and the database too.** One word everywhere. But programs and saved settings files use these words, and nobody who reads the console sees them.
- **Keep our names and explain them.** Cheaper. Everybody would still have to learn a second word for something that they know.
- **A page only for administrators,** with a line for each thing that counts for all teams. It would show the same settings in two places.

## Consequences

- Older decision records say "route" and "tool server". They stay as they were written.
- Whoever reads the API beside the console has to know that a route is a virtual model.
