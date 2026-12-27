# 0073. A limit can count for a provider account, with all of its models

- **Version:** 1
- **Status:** Accepted. Adds to [0052](0052-limits-and-alerts-v1.md)

## Context

A limit could count for a person, an application, a team, a model, or everybody together. But a provider sends its bill, and sets its quota, for an **account**: one key, with all the models behind it. "This key may cost ₹5,000 a day" could only be written as one limit for each model, whose sums nobody checks, and a model that is added later had none.

## Decision

**"Each provider account" is one more answer to "who has it".** Every model of the account counts in the same counter.

**A condition can name an account:** `provider = groq`. So one account gets a limit of its own, and "each provider account, except groq" is possible as well.

**It works like a limit about a model.** It is asked when a model is about to be tried, in the same step in Redis. If nothing is left, the key is not used, and the request goes to the next model of the route that belongs to another account. Only if there is none does the caller get a 429, which names the limit.

**The page of an account shows its limits**, what is used of them, and a button for a new one with the account already filled in. The Platform team draws them for all teams. A team can draw them too, and then they count for its own requests only.

**A name that no account has is refused** when the limit is saved. It would never count, and nobody would notice.

## Alternatives considered

- **A field "budget" in the account itself.** Easy to find, but a second kind of limit: with its own counter, own alerts and own rules for an empty Redis. The button on the page of the account gives the same convenience.
- **Only the limits that the provider offers.** Some have none, they are set in a different place for each provider, and a key that has reached them answers with an error first. We would learn about it from failures.
- **The same condition for guardrails.** Policies look at a question before anybody knows which account will answer it, so there the question has no answer.

## Consequences

- An account that is used by several teams needs a limit of the Platform team. The limit of a team counts only what that team sends.
- A request that has moved to another account may cost more there. The budget of the team still holds.
- Without any limit about models or accounts, Redis is asked once for each request, as before. With one it is asked once more for each model that is tried.
