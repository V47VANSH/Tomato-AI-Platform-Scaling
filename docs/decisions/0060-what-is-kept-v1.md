# 0060. A team decides how long its texts are kept, and who reads them

- **Version:** 1
- **Status:** Accepted

## Context

Traces keep the text of questions and answers for seven days, without personal data. Whoever may read messages in a team can read all of them. For most teams that is right. An application about salaries, or a team with a strict contract, needs less: fewer days, fewer readers, or no text.

## Decision

**A team chooses how many days, from seven down to none.** More than seven is not possible. Only an admin of the team chooses.

**An application can be stricter than its team, and never looser.** It can keep no text, and it can say who reads it: everybody whose role allows it, only the person who answers for the application, or nobody. An admin is not an exception. An admin can open it again, and that stands in the audit log.

**Text that is not wanted never leaves the gateway.** The gateway knows both choices and leaves the text out of the trace. Everything else in the trace stays: who, when, which model, cost, time, and how often a guardrail found something.

**Fewer days count at once.** The control plane shows nothing that is older, and each hour it deletes it from the database.

**People say whether an answer was good,** with a reason from a short list. A free text could contain personal data, and nobody would have taken it out.

## Alternatives considered

- **Keep everything and only hide it.** Simple, but what is stored can be stolen or asked for.
- **Write the number of days into each trace.** Then a new choice would not count for what is already there.
- **Let the team choose more than seven days.** A promise to all employees is easier to keep if it is the same number everywhere. Whoever needs examples for longer saves them in a data set.

## Consequences

- Without its text a request cannot be used to try new checks, and nobody can say later why an answer was strange.
- A gateway that starts from an old copy of the settings, from before this choice, keeps no texts until it has a new one.
- What an application kept before it chose "no text" stays until its days are over.
- Conversations with agents are kept by the agent runtime in their own way ([0059](0059-agents-are-applications-v1.md)). Who reads them follows the same choice.
