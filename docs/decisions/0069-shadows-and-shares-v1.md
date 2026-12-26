# 0069. Copies try a model without risk, and one report compares the models of a route

- **Version:** 1
- **Status:** Accepted

## Context

A team wants to know whether a cheaper model is good enough. An evaluation asks it saved questions ([0066](0066-evaluations-v1.md)). Real questions of today can be different. There are two ways to try a model with them: give it a share of the requests, or give it copies whose answers nobody sees. The first one was already possible with weights. Missing were the copies, and numbers that compare.

## Decision

**A route of a team can name one more model, its shadow, and a share of the requests.** After the caller has the last word, the gateway sends the same question to the shadow.

**A copy is less important than every live request:**

| Rule | Why |
|---|---|
| It begins after the answer has left | The caller never waits for it |
| It takes one of the places that evaluations use. None is free: there is no copy | A busy gateway stops copying first |
| It stops at 80% of a budget, as evaluations do | An experiment never uses up the money of the callers |
| It does not count for the limit of requests per minute of the key | The caller did not ask twice |
| Only one try, and no other model helps out | The report is about this model |
| It is not taken from the cache, not kept there, and does not change which model a conversation stays with | The next caller must not notice it |

**The guardrails hold for a copy too.** Whatever was hidden stays hidden, and an answer that is not allowed is not kept. Only checks that ask somebody outside are left out: they passed the same question a moment ago, and nobody reads the answer.

**What is copied:** live chats that went by the route of the caller's own team and ended well. No calls that name a model, no answers from the cache, no evaluations.

**A copy has a trace of the kind `shadow`,** with the id of the original in `parent_request_id`. Its money is in the ledger of the team. It is in no summary and not in the list of requests, because nobody asked it.

**One report for each route compares its models with real requests:** how often each was asked first, how often it failed, how long it took, what it cost, and what people thought of its answers. Shadow and original stand beside each other for the same questions. The newest pairs can be opened to read both answers.

**A request counts for the model that was asked first,** also if another one answered in the end. Time and cost count only answers that the model gave itself.

## Alternatives considered

- **Send the copy at the same time as the original.** Both would see the same load at the provider. But then the copy competes with its original for places and quota, and its cost is paid even if the original fails.
- **Put copies into a queue for another service.** They would survive a restart. The texts of requests would then be stored in one more place, for an experiment that can miss some.
- **Let the Platform team copy requests of all teams.** The asking team pays, and its text goes to a model it did not choose. So only the team itself can switch this on, for its own routes.
- **Count a request for the model that answered.** A model that fails often would look like one that is seldom asked, with perfect answers.
- **Say which model has won.** It needs a measure of quality that fits the team. The report shows numbers, and says when fewer than 100 requests are behind them.

## Consequences

- A team pays twice for each copied request. The form says so.
- The report reads single traces, so it covers at most 30 days and only the requests whose traces are still there.
- Under heavy load there are fewer copies than the chosen share. Those that are left are from quieter moments.
- When a gateway stops, copies that are running end without an answer. What they have used is paid for.
