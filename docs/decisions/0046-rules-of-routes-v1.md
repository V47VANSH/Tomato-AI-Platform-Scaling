# 0046. A route has rules for each of its models

- **Version:** 1
- **Status:** Accepted

## Context

A route was a list of models and one of four strategies. Everything else was fixed in the code: two tries, the same errors that lead to the next model, the caller's own settings for every model. Teams need more:

- a model that may only be used for one region or one application,
- another temperature or a shorter answer for the model that stands in,
- a provider that refuses requests which another one accepts,
- a conversation that does not change its model in the middle.

[TrueFoundry](https://www.truefoundry.com/docs/ai-gateway/virtual-model-advanced) has most of this in its virtual models.

## Decision

**For each model of a route, all optional:**

| Rule | Meaning |
|---|---|
| Tries, pause | How often it is asked before the next one: 1 to 5 |
| First word | How long it may take, in place of 10 seconds |
| Also go on after | Errors that usually go back to the caller, such as 400 |
| Never a stand-in | It is asked only as the first choice |
| Settings | Take the place of the caller's, in OpenAI's format |
| Headers | Sent along to the provider. Never secret: keys belong to the provider account |
| Only for | Conditions about the application, its environment, or labels. All must hold |

**For the whole route:** a fixed order as a fifth strategy; a model whose first word lately took too long moves to the end; a conversation stays up to an hour with the model that answered it.

**Labels** are a new optional header, `X-Tomato-Labels: region=south, tier=gold`.

**Rules can only add to the usual list of errors.** Whoever forgets 503 in a list of their own would switch off the failover without noticing.

**If every model refuses a request, the caller gets the refusal** and not "try again later". Trying again would never help.

**Settings cannot touch the question:** not the messages, the tools, the demanded format or the stream. The gateway checks these, and would check something else than what the provider gets.

## Alternatives considered

- **Rules as a program**, such as small scripts. Can do everything, but nobody can check in a form what a script will do, and it would run in the way of every request.
- **Conditions with "not", "larger than" and nested groups.** Nobody has asked for it. Two models with two conditions cover most of it.
- **A route per case**, without conditions. Then every caller has to know the cases, and a route exists so that they do not.
- **Remember the model in the gateway's memory.** The next request of the conversation usually reaches another gateway.

## Consequences

- A label is what the caller says, so it must not protect anything. Application and environment come from the key.
- A question in Anthropic's own format, sent to a provider of the same format, takes only `max_tokens` from the settings. The other names mean something else there.
- A conversation that stays needs one look into Redis, 50 ms at most. Without Redis it may change its model.
- An hour and not a day: a caller who invents a new conversation for each request would fill the Redis that counts the budgets.
