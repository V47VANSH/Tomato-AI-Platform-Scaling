# 0056. A person allows single calls of tools, with exactly these values

- **Version:** 1
- **Status:** Accepted

## Context

A model that may cancel orders will one day cancel the wrong one. To take the tool away is no answer, because most calls are right. For the calls that matter, a person should look first, and see what will really happen.

## Decision

**A call waits for two reasons:** its tool is marked so, or a rule says so. A rule names tools, what they do, and values, such as "`amount` over 500". It asks a person, or forbids the call. A team makes rules for itself, and the Platform team for all teams or chosen ones.

**A rule only makes things stricter.** A value that is missing, or that cannot be compared, counts as if the rule were about it. So a call with the amount "six hundred" waits too.

**An approval is for exactly these values, once, within a day.** The gateway makes a fingerprint of who asks, the tool and the values. Another amount, or the same call a second time, needs a new approval.

**Nothing is held open.** The caller is told at once that the call waits and that nothing has happened, and sends the same call again after the approval. People take hours, and connections do not last so long.

**Somebody else decides.** Whoever wanted a call cannot allow it, and the database refuses it too. The right for it is `tool_calls.approve`, which Managers and Admins of the team have. A refusal needs a reason, because the model reads it. For an hour, the same call then gets the same answer.

**People see the values without personal data.** There is a sign in place of each piece, such as `<EMAIL_1>`.

**If nobody can be asked, the call does not happen.**

## Alternatives considered

- **Hold the connection open until somebody has decided.** Easier for the caller. It would need every program in between to wait for hours, and a restart would lose the call.
- **Approve a tool for an hour, or for a conversation.** Fewer questions. A model that somebody has misled would use this hour.
- **We make the call ourselves after the approval.** Then the result reaches nobody, and the call happens at a moment that the caller does not know.
- **A small language for rules.** It could say more. People who are no programmers could not read it, and a rule that nobody understands protects nobody.

## Consequences

- A program must be ready to send a call again.
- Such a call asks the control plane, so it is a few milliseconds slower, and refused while the control plane is away. Other calls do not notice.
- Behind the key of an application there is no person. Whoever operates the application and has the right can allow its calls.
- After a change of our encryption key, open approvals no longer fit, and somebody has to give them again.
- Whoever decides sees `<EMAIL_1>` and not the address. For the values themselves they have to ask the person who wanted the call.
