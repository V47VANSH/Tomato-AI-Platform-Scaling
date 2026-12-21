# 0020. Prometheus for resources, shown in our console

- **Version:** 1
- **Status:** Accepted

## Context

At corporate scale, resources must be watched and planned. Request traces say what happened to a request; they do not say that memory is filling up or that a quota ends in an hour.

## Decision

- Every service exposes standard metrics; Prometheus collects them every 15 seconds and evaluates alert rules.
- A **System health** page in the console shows, per service: copies running, CPU, memory, open connections, queue depth and age, error rate, and the share of each provider's quota used.
- Quota is read from the providers' own rate-limit headers where they send them, and counted by us where they do not.
- A **Capacity** view compares current load with the tested limit of each service and estimates when it is reached.
- Labels are limited to service, provider, model, route and status. Team ids stay out, because each new label value multiplies stored series; spend per team comes from Postgres.

## Alternatives considered

- **Grafana.** Excellent and standard, but a second console with its own login. Its dashboards can be added on top, since the metrics are the same.
- **A hosted monitoring service.** Less to run, but an outside dependency with limits on free use.
- **Our own metrics tables.** Would rebuild Prometheus badly.

## Consequences

- One more container, with 15 days of data kept.
- If Prometheus is down, the health page says so and requests are unaffected.
- Alerts appear in the console and can be sent to one webhook.
