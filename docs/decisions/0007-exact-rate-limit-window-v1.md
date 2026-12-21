# 0007. Exact sliding window for requests per minute

- **Version:** 1
- **Status:** Accepted

## Context

The evaluators create a team with a chosen `rpm` and will probably send one request more than allowed.

## Decision

Keep the times of the last minute's accepted requests in a Redis sorted set. Count, decide and add in one script. Refused requests are not counted.

## Alternatives considered

- **Fixed window.** Allows double the limit across a minute boundary, and a test that crosses it would fail.
- **GCRA (leaky bucket).** Uses almost no memory, but with a full burst it can also admit nearly double in one minute.

## Consequences

- The rule is exactly "N in any 60 seconds", and `Retry-After` is exact.
- Memory grows with the limit. That is fine for hundreds per minute and would need changing for tens of thousands.
