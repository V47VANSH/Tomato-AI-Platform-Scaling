# 0028. Test hooks enter through the gateway and are fenced in

- **Version:** 1
- **Status:** Accepted

## Context

The brief requires two addresses that work without a login: one creates a team with a key, the other lists providers. On a public
deployment anyone can call them, and a created key can spend our provider quota.

## Decision

**Path.** Both addresses are on the gateway, the only API that outside callers use. The gateway answers the provider list from memory. It passes
team creation to the control plane, which is the only service that creates teams and keys.

**Switch.** `TOMATO_EVAL_HOOKS` is off by default. The gateway and the control plane each check it. When it is off, both addresses give the same
404 as an address that does not exist.

**Between the services.** The control plane's internal addresses listen on a separate port that is never published. Each calling service has its own
token, and the control plane keeps a list of what each may call. Only the gateway may ask for a test team.

**While the hooks are on:**

| Risk | Limit |
|---|---|
| Creating endless teams | 60 a minute and 300 a day from one address, 1,000 a day in total. After that 429 |
| Spending our quota | A default budget and rate limit when none is given. All test teams together also share one daily allowance; past it the answer is 429 `budget_exceeded`, and its message says why |
| Reaching other parts | The key works for LLM requests only, on the shared default route. It has no tools, documents, agents or console access |
| Old keys lying around | Test keys expire after 7 days, and their teams are then disabled |
| Harmful input | At most 20 blocked topics of 100 characters each, treated as plain text and never as a pattern. Unknown fields are ignored |
| Leaking names or keys | The list holds only providers that the test route uses. The answer with the key is never logged or stored by a cache |

A `budget_inr` or `rpm` that the caller chooses is applied exactly as sent. The shared allowance is separate, so tests of limits see the numbers they asked
for. All amounts above are settings and first guesses.

The caller's address comes from our own proxy. A forwarding header sent by the caller is not trusted.

## Alternatives considered

- **Hooks on the control plane's public address.** One step fewer, but testers would need a second address, and the service that holds every setting would accept
  callers without a login.
- **The gateway writes the team itself.** It would need write access to the settings database, which it must not have.
- **A secret for the hooks.** Safer, but the automated tests do not send one.
- **Lower a large budget without saying so.** Protects the quota, but tests of accounting would then see wrong numbers.

## Consequences

- Someone could use up the day's 1,000 teams or the shared allowance and so block the testers until the next day. An alert fires at 80% of either, and both can be raised without a release.
- While the control plane is down, no test team can be created and the answer is 503.
- A real client leaves the switch off.
