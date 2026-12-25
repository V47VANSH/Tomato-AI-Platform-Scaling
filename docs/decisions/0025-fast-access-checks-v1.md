# 0025. Opaque keys and short passes, checked in memory

- **Version:** 1
- **Status:** Accepted

## Context

Every request must be tied to a team, an identity and a role. The check must be fast, scale with more gateways, and still react quickly
when a key is revoked or a role changes.

## Decision

**What a caller presents**

| Caller | Presents | Carries | Used at |
|---|---|---|---|
| Application, agent, service, person in code | API key: `tmt_` and 32 random bytes | Nothing readable. It is only a reference | Gateway, MCP gateway, agent runtime |
| Person in the console | Supabase login token, up to 1 hour | Who they are | Control plane only |
| Person using the playground or an agent from the console | A **pass**: signed token, 5 minutes | Person and team. **No role** | Gateway, MCP gateway, agent runtime |
| Customer in the support chat | A **customer pass**: same kind of token, requested by the chat's server ([0027](0027-customers-and-employees-v2.md)) | Customer and team. No role, no console access | Agent runtime |
| Agent acting for someone | Its own key, plus that person's or customer's pass in `X-Tomato-On-Behalf-Of` | Both identities | MCP gateway, agent runtime; gateway records it |

**How it is checked**

1. Hash the key with SHA-256 and look it up in memory. For a pass, check the signature with a public key already in memory.
2. That gives the team and the identity. The identity's **current** role comes from the same in-memory settings.
3. Each role is prepared in advance as a set of permissions, tools and knowledge bases, so a check is one lookup.

**Each key also says what it may be used for:** models, tools, agents, customer passes or reports. The use and the role must both allow a request, so a key made for
one purpose is useless for another.

**The report key** lets an employee ask "which team spent the most yesterday?" from an AI assistant:

- It works only on the platform's own MCP server, and only for its reading tools: spend, usage, delay and errors. LLM requests, other tools and agents refuse it.
- It shows what its owner may see in the console at that moment, for the team it was made in. Made in the Platform team, it covers all teams. It never shows message
  text or keys.
- The MCP gateway passes the key itself to the control plane, which checks the key and the role again and answers with the same code as the console. The MCP
  gateway cannot ask in someone else's name.
- The tools take only dates, a team and a grouping. They never take a database query.
- It lasts 30 days at most, allows 30 requests a minute, and stops when its owner loses the role or leaves, as fast as any other key.

No database or network call is made to check a key. Roles are never written into a key or pass, so changing a role needs no new keys.
The LLM gateway checks the team, model and route. Tools are checked by the MCP gateway and documents by the agent runtime, each with
the same settings.

**How fast a change takes effect**

| Change | Normally | If the message is lost | If our control plane and Redis are both down |
|---|---|---|---|
| Key revoked, role changed, person removed | Within 1 second | Within 10 seconds | Not until contact returns |
| Same, in the console itself | Next click | Next click | Console is down |

An answer already streaming is allowed to finish, within its 60-second limit.

**What happens without waiting:** "last used" times, usage, traces and refused attempts are written afterwards. **What does wait:** an admin
change and its audit entry are saved together or not at all.

## Alternatives considered

- **Signed tokens as API keys.** No key table in memory, but a leaked token stays valid until it expires unless every gateway keeps a list of revoked ones, which is the same table again.
- **Ask Redis or the database each time.** Changes apply at once, but every request waits, and their outage becomes ours.
- **Ask Supabase each time.** Same problem over the internet.
- **Role inside the pass.** One lookup fewer, but a demoted person keeps the old role for up to 5 minutes.

## Consequences

- A stolen report key shows spend figures until it expires or is revoked. It cannot spend money, change anything or read a conversation.
- Memory grows with the number of keys: about 500 bytes each by estimate, so 10,000 keys need about 5 MB. A benchmark of the real gateway measures size and time.
- The last column of the table is a deliberate trade: we keep serving customers during an outage and accept that a revocation waits. An alert fires when a gateway has had no contact for 1 minute.
- The pass signing key is held only by the control plane and can be replaced without downtime, because gateways accept the old and new public keys for a while.
