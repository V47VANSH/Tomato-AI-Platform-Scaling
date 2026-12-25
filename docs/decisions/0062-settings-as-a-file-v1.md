# 0062. The settings of a team are one file

- **Version:** 1
- **Status:** Accepted

## Context

A team has settings on many pages: applications, routes, limits, guardrails, rules for tools, skills. With 40 teams, people want to keep them beside their code, see a change before it happens, and give a new team what another one has.

## Decision

**A team can take all its settings out as one JSON file, change it, check it, and apply it.** The file has names instead of ids, and no key or secret.

- **A check is the same work as applying, taken back at the end.** So a check cannot say "fine" about something that then fails, and it shows exactly the entries that the audit log would get.
- **All or nothing.** With one problem in the file, nothing changes. The answer names every problem, not only the first.
- **The file can do nothing that its reader could not do by hand.** Every item goes through the same functions as the pages: the same rights, the same checks, the same audit log.
- **What is not in the file stays,** and the answer lists it. Whoever wants the file to be the whole truth says so, and then it is removed, in those parts that the file has.

## Alternatives considered

- **A provider for Terraform or another tool of its own.** The usual way in large companies. It needs a program that we would have to publish and keep. The address of our API and this file are what such a program would be built on.
- **Compare two files and show the difference.** Quick to build, but it would not find a missing right, a name that is taken, or a model that the team may not use.
- **Take the settings from a Git repository by ourselves.** The platform would need access to the repositories of all teams.

## Consequences

- Left out, because they hold secrets or belong to people: keys, roles and members, provider accounts, servers of tools, places for alerts, and access to things. Agents and knowledge have versions and documents of their own.
- An application cannot be removed by a file, because costs are found by its name. The file can switch it off.
- Models and groups that another team shares are named as the reader sees them. In a team that may not use them, the check says so.
