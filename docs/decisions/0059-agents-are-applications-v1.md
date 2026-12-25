# 0059. An agent is an application that thinks

- **Version:** 1
- **Status:** Accepted

It replaces the part of [0018](0018-agents-and-approvals-v1.md) about how an agent is kept, and the part of [0024](0024-identities-and-audit-v2.md) about the identity of agents.

## Context

Anybody in the company should be able to make an agent without writing a program: instructions, a model, and tools. Other teams have agents already, which run on their own servers. Both can do damage, so for both somebody has to answer, their rights have to be in one place, and it must be possible to stop them at once.

An application has all of this already: an owner, lists of what it may use, limits, a data level, traces and an off switch.

## Decision

**An agent is an application, with the same id.** Everything that is said about applications counts for it. One that runs elsewhere comes with an ordinary key of its application. Switched off, that key stops within a second.

**One that we run has versions.** A version is the instructions, the model, and a list of tools, knowledge bases, skills and other agents that somebody has ticked. It never changes. Making one live needs a right of its own, and an older one can be made live again.

**It has no key.** The agent runtime asks the control plane for a pass that lasts five minutes and names the agent, and the person it works for. With it, the runtime uses the same gateways as everybody else. So limits, guardrails, prices, data levels and approvals need no second place.

**For a person, an agent may only do what both may do.** The gateway cuts the two lists for each call. By its timetable it works for nobody, and only its own role counts.

**A call that needs a person ends the turn, and not the run.** The conversation is kept. When somebody has decided, the run goes on at the same place, days later too. Nobody approves a call that was made for themselves ([0056](0056-approval-of-calls-v1.md)).

**What was said is kept twice:** once encrypted, so that the agent and the person can go on, and once without personal data, for colleagues who may read messages. The encrypted one can be opened only for the person who asked.

**A run whose process is gone fails, and is not repeated.** Nobody knows whether its last call of a tool has happened.

## Alternatives considered

- **A framework for agents,** such as LangGraph. It brings its own storage, its own way to wait for a person, and its own connections to models. We would have to put our rules around all three. The loop itself is short.
- **A stored key for each agent.** Simple. A key can be copied, works for every person at once, and says nothing about whom the agent works for.
- **Repeat a lost run from its last step.** Fine for a search. For a refund it could pay twice.
- **Let the person's rights alone decide.** Then an agent for news could delete whatever its reader may delete.

## Consequences

- Agents that ask each other stop after three in a row, and each run has a limit for steps, seconds and tokens.
- The runtime holds many waiting runs, because most of the time it waits for a model. A run that waits for a person needs nothing but a row in the database.
- With another token of the runtime, old conversations can be read without personal data, and nobody can go on with them.
- The console asks every one and a half seconds whether an answer is there. Words do not appear one by one yet.
