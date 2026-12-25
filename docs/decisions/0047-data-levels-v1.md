# 0047. Data only goes to models that may get it

- **Version:** 1
- **Status:** Accepted

## Context

Each provider account says what the most sensitive data is that may be sent there: public, internal, confidential or restricted. A second person approves that ([0042](0042-provider-accounts-v2.md)). Until now it was only shown, and nothing
followed from it. Tables of this kind are common, and people are expected to follow them by hand.

The most dangerous moment is a failure. A team chose a model that may get contracts, the model is down, and the gateway goes on to the next one in the route.

## Decision

**Every request has a level, and only models that may get it are asked.** That holds for a named model, for every model of a route, for whatever stands in after a failure, for embeddings and the other tasks, and for counting tokens.

**Where the level comes from:**

1. The caller says it: a new optional header, `X-Tomato-Data-Level: confidential`.
2. An application can have a least level. A caller can then say that a request is more sensitive, and not that it is less.
3. Without either, a request counts as internal.

**No model left means a refusal** (403) that names the level. The gateway does not choose a model that is "nearly right".

**An unknown level goes nowhere.** Settings with one are refused as a whole. A request without one, which would be a mistake in our own code, finds no model.

**Lowering an application's level needs the right to decide about access**, raising it only the right to manage applications.

**The trace says which level a request had.**

## Alternatives considered

- **Find out the level from the text.** A model or a list of words would guess, and a wrong guess sends a contract to the wrong place. Personal data is looked for anyway, and hidden for every provider.
- **Leave it to conditions in routes** ([0046](0046-rules-of-routes-v1.md)). Then every route has to get it right, and whoever makes a new one can forget it. This rule has one place.
- **Treat a request without a level as confidential.** Safer, but all of today's accounts are for internal data, so nothing would work until everybody had set something. A team that wants it sets it for its application.

## Consequences

- A caller who does not know that a text is confidential does not say so. The header is only as good as whoever writes it. For knowledge bases the level will come from the document itself.
- A level holds for one request. That it stays with a conversation comes with the knowledge bases, because there the text of an earlier turn has a level of its own.
- A person who asks from the playground has no application, so their requests count as internal.
