# 0041. One way to give access to everything

- **Version:** 2
- **Status:** Accepted

## Context

A team uses models, routes, tools, knowledge, guardrails, prompts and agents. The first design gave each of them its own table and page for "who may use it", and custom models had none: once approved,
every team could use them. With seven kinds of things that means seven ways to learn, seven places for a mistake, and no answer to "what may this application reach?".

[TrueFoundry](https://www.truefoundry.com/docs/ai-gateway/gateway-access-control) gives access to provider accounts, MCP servers and guardrail groups in one form: a user or a team, as user or as manager. Our design takes that idea further.

## Decision

**A role says what somebody may do** ([0015](0015-roles-and-permissions-v2.md))**. An access list says what they may do it with.** Both must say yes.

**Things and boxes.** Everything that can be used is a *thing* with one owner: a team, or the Platform team for the whole company. Some things are in a *box*: a model in a provider account, a tool in an MCP
server, a document in a knowledge base. Access to the box gives everything in it. A thing in a box can also be given alone.

**A grant** says who may use, manage or approve a thing, who gave it, and until when. "Who" is one of: everyone, a team, a role in a team, a person in a team, an application, an agent.

**The rule**, in this order. All must hold:

1. The thing belongs to the caller's team, or its owner has given it to the caller, and the grant has not ended.
2. If the caller's team keeps this thing for chosen people, roles, applications or agents, the caller is one of them. So a team can be stricter than the owner, and never looser.
3. An application that is limited to its own list gets only what its team chose for it by name.

An agent that works for a person needs the thing twice: once as itself, and once through that person.

**A route is a thing too.** Whoever may use a route needs no access to the models behind it. That is what routes are for: a team can offer one door and keep the models themselves closed. The team that owns
the route can only put models into it that it has got itself.

**New things are private.** They belong to their team, and nobody else sees them, until the owner gives them to somebody or lets others see that they exist. What comes from outside also needs a second person first ([0011](0011-custom-models-and-mcp-v1.md)).

**Asking.** "My access" shows what I may use, why, and until when. Whoever sees a thing that they may not use can ask for it. Somebody who manages the thing decides, never the one who asked. Yes writes the grant.

**What a refusal says.** A name that the caller's own team knows is refused clearly: "You may not use this. You can ask for access in the console." A name that only another team knows looks as if it did not exist.
So nobody searches for a mistake in their program when they only lack access, and nobody learns by guessing what other teams have.

**One place answers.** One function in the database, `control.usable_things`, holds the rule. The console, the settings of the gateways and the search in documents all ask it. A gateway does not know the rule:
its settings hold the finished lists, with the end date of each entry, so a request costs one look into memory and an end date counts to the second. What everyone may use is there once. The list of a key or a
person holds only what is different for them, because 2,500 full lists of 400 models would be ten times as large and slow down every change.

## Alternatives considered

- **A list for each kind of thing.** The first design. Each is simple alone, and nobody can explain all seven.
- **Let each gateway work out the rule.** Smaller settings, but the same rule in Go, in Python and in SQL would sooner or later say three different things.
- **A policy engine such as OpenFGA or Cedar.** Made for this and more general. It would be another service in the path of every change, for a rule that fits on one page of SQL.
- **Grants only, without rule 2.** Then the owner of a model would have to know the people of 40 teams, or a team could not keep an expensive model for a few.
- **"Not on the list" instead of "keep it for".** Exceptions that forbid are easy to write and hard to read: a new role would have access until somebody remembers to forbid it.

## Consequences

- What every team could use before stays given to everyone. New custom models are given to chosen teams or to everyone, and the second person who approves them sees to whom.
- The refusal tells somebody that their own team has a thing which they do not have. That is no secret: the console shows it to them too, so that they can ask.
- The names of teams are visible to whoever may share something, because one cannot give a thing to a team without naming it.
- Settings grow with the number of different lists, not with the number of keys: keys with the same access share one list.
- Whoever may not use the default route gets no fallback for a model asked by name, and is refused when they write `auto`. Falling back to something they were not given would go around the list.
- A grant to a role or a person counts in one team. Somebody in two teams may have a model in one and not in the other, because each team pays for its own requests.
