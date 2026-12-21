# 0006. Micro-rupees, reserve then settle

- **Version:** 1
- **Status:** Accepted

## Context

Many requests from one team can arrive together, and the real cost is known only at the end. A short request can cost less than one paisa.

## Decision

- Money is an integer number of micro-rupees.
- Before a call, reserve the estimated cost. Afterwards, replace it with the real cost.
- A request is admitted while `spent + already reserved` is below the budget. Its own estimate is not counted against it.
- The settlement script also appends the usage record, so enforcement and accounting cannot disagree.
- Free-tier models use their published paid price.

## Alternatives considered

- **Check spend only after each call.** Fifty parallel requests could all pass and overspend fifty times.
- **Refuse when the estimate would not fit.** Never overspends, but a team with a small budget is refused its first request because `max_tokens` is large.
- **Paise.** Rounds small requests to zero or doubles them.

## Consequences

- A team can go over by at most about one request. This is stated in the API documentation.
- If Redis is unreachable, [0019](0019-redis-outage-v1.md) applies and a small, bounded overspend is possible.
- A crashed gateway leaves reservations behind, so a sweeper releases them after five minutes.
