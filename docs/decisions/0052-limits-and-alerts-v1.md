# 0052. Limits for persons, applications, models and the company, and alerts before they are reached

- **Version:** 1
- **Status:** Accepted

## Context

A team has a budget, a cap from the Platform team, and requests per minute for each key. That does not answer the usual questions of a company: "nobody may spend more than ₹200 a day", "the night report may not take the whole budget", "the most expensive model only 1,000 times a day". And whoever reaches a budget learns it from a refused request.

## Decision

**A limit is a line that somebody has drawn**: who has it (each person, application, team or model, or all together), for how long (a minute up to a quarter, or in total), and how much, in rupees, tokens or requests. As with policies ([0050](0050-guardrail-groups-and-policies-v1.md)) it can be for some requests only. A team draws lines for itself. The Platform team draws them for all or for chosen teams, and those teams see them and cannot change them.

**A request must fit into all of them**, and into the budget and the cap as before. No limit makes another one bigger.

**They are counted where budgets are counted**: reserved and settled in one step in Redis, so many requests at once cannot pass a limit together. The usage record names the limits that it counted in, so the ledger can fill an empty Redis again. A limit counts from the moment it is made.

**A limit about a model is asked for each model.** If it is used up, the request goes to the next model of the route. Only if there is none is it refused.

**A refusal names the limit** and says when it begins anew.

**At 75, 90, 95 and 100 percent there is an alert**, once for each step. It stands in the console, and is sent to the channels that the team has added: a Slack room, or a program of its own. An alert about a limit of the company goes to the Platform team and to the team it is about.

**"Only warn"** refuses nobody and sends the alerts all the same.

## Alternatives considered

- **Budgets inside each key.** Then a person with three keys has three budgets.
- **Refuse when a model limit is used up**, even if the route has another model. Simpler, but the caller loses an answer that the route was made to give.
- **Let the control plane look for alerts every few minutes** in the ledger. No code in the gateway, but a limit for an hour would be over before anybody hears of it.
- **Alerts by email.** Needs a mail service. A channel to an own program can send mails.

## Consequences

- Every limit is one more counter for a request, in the same step in Redis.
- A person has a limit only when they use their own key or the console. A key of an application is nobody's, and a limit for persons does not count for it.
- While Redis is away, each gateway allows a hundredth of a limit, and its share of a limit for a minute ([0019](0019-redis-outage-v1.md)).
- Limits for a minute are not in the ledger. After a loss of Redis they begin at zero.
- The address of a channel is a secret, because whoever knows it can write into the room. It is encrypted, and the console shows only the host. It must lead to the public internet, so nobody can reach our own services with it.
- An alert that cannot be delivered is tried six times. After that it stands only in the console.
