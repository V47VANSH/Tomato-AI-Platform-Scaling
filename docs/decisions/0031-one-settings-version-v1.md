# 0031. One version for all settings; an unknown key asks for newer settings

- **Version:** 1
- **Status:** Accepted. Refines [0012](0012-settings-refresh-v1.md)

## Context

Record 0012 says that gateways hold all settings in memory, notice a change quickly, and look an unknown key up before they refuse it. It leaves open how a gateway knows
that something changed, and how the looked-up key joins the settings in memory. A key that arrives alone needs its team, role and routes too, and must disappear again when it is revoked.

## Decision

**The database keeps one version for all settings.** Every change to a team, key, role, person, provider, model, price or route gives it a new random value, in the same transaction. The
database does this itself, so no code can forget it, and changes made by hand count too.

**There is one question: "is there something newer than this version?"** The control plane answers "no" after reading a single row, or sends the whole snapshot. Three things ask it:

- the timer, every 10 seconds
- the message on Redis
- a key that the gateway does not know. If nothing is newer, or the key is not in the newer settings either, it does not exist

**Only one question per gateway is on its way at a time.** Callers who come during one share the next one. It must be the next, because the running one may have been answered before
their key was made. A flood of invented keys therefore costs the control plane one small query at a time.

What does not have the form of a key is refused without any question.

Everything in a snapshot is prepared before use, and a snapshot that does not fit together is refused as a whole. The last good one stays, and the log says why.

## Alternatives considered

- **Look up one key alone**, as 0012 first described. Less data for each new key, but a second way to load settings, rules for joining the two, and a second way for a revoked key to stay
  alive by mistake.
- **A hash of the snapshot as version.** Needs no table, but the whole snapshot must be built to answer "nothing new".
- **A counter as version.** Easier to read, but after restoring a backup the same number could mean something else.

## Consequences

- Each change makes every gateway load everything again. With 1,000 keys that is about 400 KB. Far above 10,000 keys, sending only the changes would be the next step.
- Changes to settings save one after the other for a moment, because they all write the same row. People make a few changes a minute, so nobody notices.
- Refusing a snapshot because of one mistake also holds back the correct changes in it. The alternative is a team that silently loses a route. The control plane sends only what its database
  has checked, so it should never happen.
