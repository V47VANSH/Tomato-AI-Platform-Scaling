# 0063. A copy of the traces can go to another system

- **Version:** 1
- **Status:** Accepted

## Context

A company like Tomato has a system for monitoring already, where its people look when something is wrong at night. Our traces are only in our console. They should be able to see both in one place.

## Decision

**The ingester sends a copy of each trace to one other system, if an address is set.** The format is OTLP, the common one of OpenTelemetry, over HTTP as JSON. So it fits every system that knows OpenTelemetry, and we need no library for it. The two settings have the names that all programs with OpenTelemetry use.

**Only numbers and names of models leave us:** team, application, route, model, tokens, cost, time and the kind of an error. No text of a question or an answer, no person, no label. Labels are left out because callers can write anything into them.

**Nothing of ours waits for the other system.** The copy is made after the trace is in our own database. If the other side is away for long, the next ones are left out.

## Alternatives considered

- **The gateways send it.** Every request would then depend on a system of others, even if only a little.
- **Keep what was not sent, and send it later.** The complete traces are with us. For a copy that people only use to look at the present, this is not worth another line in Redis.
- **The library of OpenTelemetry.** It collects and sends spans of a running program. Ours are finished when they arrive here, and the format is one small document.

## Consequences

- There is one address for the whole platform, set where it runs. A team cannot choose one of its own: its data would go to a place that nobody has approved.
- A request is one span. The tries at several providers are only counted there. The console shows them.
- A trace can arrive twice, with the same id, if Redis fails in the wrong moment. Systems for OpenTelemetry usually keep one.
