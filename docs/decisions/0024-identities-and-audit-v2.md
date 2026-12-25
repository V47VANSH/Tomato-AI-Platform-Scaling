# 0024. Agents and services have their own identities

- **Version:** 2
- **Status:** Accepted

## Context

The audit log recorded a user id. It could not show that an agent acted, for whom, or that one of our own jobs made a change.
[Uber](https://www.uber.com/blog/solving-the-agent-identity-crisis/) describes the same gap and records the whole chain.

## Decision

- Four kinds of identity: person, application, agent, service. None borrows another's login or key.
- **An application is a thing of its own.** It has a name, a team, a person who answers for it, and an off switch that stops all its keys within a second. Its keys, one for each environment, belong to it. An access list can name it ([0041](0041-one-way-to-give-access-v1.md)).
- Every one of them has exactly one role in a team, from the same list ([0015](0015-roles-and-permissions-v2.md)). Permissions to approve, and to manage people, keys or roles, work only for a person, whatever the role says.
- Every sensitive action records who did it, on whose behalf, and the request it belonged to.
- An agent may act only where three things agree: the agent's own role and access, the role and access of the person it acts for, and the tool's policy.
- Each API key names its owner, application and environment, so every rupee has a known owner.
- A person can make two kinds of key, and both must expire:
  - **Development key**, for Developers and above: a small budget.
  - **Report key**, for every role: it only reads spend and usage through the platform's own MCP server ([0025](0025-fast-access-checks-v1.md)).

## Alternatives considered

- **A shared service key.** Simple, and every action looks the same in the log.
- **Agents use the person's login.** The agent could then do everything that person can.
- **The application as a word on its key.** That was version 1. Two keys with a different spelling were two applications, nobody answered for either, and access could only be given key by key.
- **Separate role lists for machines.** Safer by construction, but a second system to learn. One rule about approvals gives the same protection.

## Consequences

- When an agent serves a customer, there is no team role to overlap with. The customer id in the signed pass limits it to that customer's records.
