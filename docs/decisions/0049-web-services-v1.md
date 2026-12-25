# 0049. Other web services are called through the gateway too

- **Version:** 1
- **Status:** Accepted

## Context

An AI product rarely needs only models. It asks a search engine, a map or a messenger, and each of them has a key that somebody pays for. Today such a key lies in every program that needs it. Nobody sees what a team spends there, and a key that leaks has to be replaced everywhere.

Everything we would need exists already for models: accounts with encrypted keys, approval by a second person, access lists, budgets, rate limits, data levels and traces.

## Decision

**A web service is a provider account with the format "web service", and each approved call is one of its models**, of the kind `service`. A call is a method and a path, such as `POST /search`. With `/` at the end, everything below it is allowed too. Nothing else of the service can be reached.

**Programs call `/v1/services/{account}/{call}`** with their usual key. The gateway adds the company's key. `GET /v1/services` lists the calls that a key may use.

**A call costs a fixed price**, which stands beside the prices of the models and is charged to the same budget. An answer that refuses the call, such as 400 or 404, costs nothing.

**A call is sent once.** It is never repeated and never goes to a second service, because it may send a message or book something. For the same reason no route can contain one. If the caller leaves before the answer, the price is charged.

**The gateway changes nothing in it.** It does not know the format, and a hidden phone number could break the call. Instead, a call with personal data, or with content that is no text, counts as at least `confidential`. So it reaches only a service that was approved for such data. A team that refuses personal data refuses it here too. The trace keeps the text without personal data.

**Little goes through.** From the caller only `Content-Type` and `Accept` go on, and from the service only the status, the type and the content come back. Errors about our key, our contract or the health of the service are told as "not available", without its words.

## Alternatives considered

- **Tables and rules of their own for web services.** The same six things would exist twice, and every later change would have to be made in both places.
- **Any path of an approved service.** Easier to set up, but whoever may search could then also delete the account.
- **Repeat calls that only read.** `GET` should be harmless, but nobody promises it. The caller can repeat it.
- **Hide personal data in the call, as for models.** It works for a text. In an unknown format it can change a number that belongs there.

## Consequences

- Services that want their key in the address cannot be connected. It would appear in logs on the way.
- An answer may have 10 MB and take 60 seconds. Nothing is streamed.
- Prices that depend on the size of a call can only be entered as an average.
- Blocked topics are not looked for: they are about questions of people, and not about documents of programs.
- Tools that a model chooses by itself come through MCP servers and not through this address.
