# 0026. Four kinds of record, each with its own rules

- **Version:** 1
- **Status:** Accepted

## Context

The brief asks for a trace per request and for personal data to stay out of logs. A client also needs to know who changed what, and
engineers need logs to find faults. One log for everything would be either too detailed to keep or too thin to help.

## Decision

| Record | Answers | Written | May be lost | Kept |
|---|---|---|---|---|
| **Trace** | What happened to this request? | After the answer | Under extreme load, counted | 90 days; text 7 days |
| **Usage** | Who spent what? | After the answer, to Redis and disk | No | Indefinitely |
| **Audit** | Who changed or approved what? | In the same transaction as the change | No | Indefinitely |
| **Service log** | Why did our code fail? | As it happens, to standard output | Yes | 14 days |

- One id joins them. We accept and pass on the standard [`traceparent`](https://www.w3.org/TR/trace-context/) header, so an agent's model calls and tool calls form one trace.
- Exported traces use [OpenTelemetry's names for AI calls](https://github.com/open-telemetry/semantic-conventions-genai), mapped in one file because the names may still change.
- Service logs are JSON lines. Following [OWASP's logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html), security events record when, where, who, what and the outcome.
- Refused logins, refused permissions and invalid keys are security events. They are counted and alerted on.
- **Never written anywhere:** keys, passwords, tokens, provider credentials, or unredacted personal data. Logging goes through one function that removes them, and a test searches all output for planted values.
- The audit log can only grow. No service can write to the table itself. They call one database function that adds a row, in the same transaction as the change, so a
  refund decision and its record are saved together or not at all.
- The function itself fills in the time and which service called. Each service may record only its own kinds of action: the agent runtime can record approvals, refunds
  and tool actions, but not a key, role or budget change.
- For an approval, the agent runtime takes the person from the signed five-minute pass and checks their current role. It never accepts a name sent beside it.
- Each row contains a hash of the row before it, in one chain per team. Every hour the latest hash of each chain goes to the service log and once a day into the backup, so
  removing the newest rows or rebuilding a whole chain is noticed too.
- Reading message text in a trace is itself an audit event.

## Alternatives considered

- **Everything in traces.** One place to look, but traces expire and may be dropped.
- **An outside logging product.** Good at search; adds cost and sends data out. Standard output in JSON lets a client connect one.
- **Audit through the queue.** Faster, but a change could succeed without its record.
- **The agent runtime asks the control plane to write the entry.** One writer, but the refund and its record would be two separate saves, and one could fail.

## Consequences

- We follow these standards. We do not claim certification such as SOC 2 or ISO 27001, which needs an outside audit.
- Each audit write waits for the previous row's hash, so recorded actions within one team are saved one at a time. Teams do not wait for each other.
- An agent runtime that was taken over could still record a false approval in its own area. The entry would carry its name as the writer, and could not be removed.
