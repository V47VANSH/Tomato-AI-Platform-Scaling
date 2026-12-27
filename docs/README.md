# Documents

The design of the Tomato AI Platform, for anyone who wants to understand, judge or run it.

| Document | Answers |
|---|---|
| [Product](product-v3.md) | Who uses each part, how the demo runs, and what must be true at the end |
| [Architecture](architecture-v7.md) | The services, where the files are, one request step by step, security, and a glossary |
| [Database](database-v5.md) | Every table, who owns it and why it exists |
| [Operations](operations-v5.md) | Targets, capacity, metrics, alerts, and what happens in each outage |
| [How it grows](scaling-v1.md) | Charts: how far it goes, how gateways are added, and what breaks first |
| [Decisions](decisions/README.md) | Each choice, what else was considered and what it costs |
| [Change log](CHANGELOG.md) | What changed in these documents, when and why |

New to the project? Read Product, then Architecture. How the system is tested is described beside the [tests](../tests/README.md).

## This folder is nearly frozen

Each file name carries its version, such as `database-v5.md`, and only the current version is here. A document changes only for a good
reason, which is written in the [change log](CHANGELOG.md). Older versions are kept in `docs/archive/`, which appears with the first
change. The full rules: [Contributing](../CONTRIBUTING.md#the-documents-are-nearly-frozen).
