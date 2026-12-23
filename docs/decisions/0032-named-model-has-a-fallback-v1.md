# 0032. A model asked for by name also has a fallback

- **Version:** 1
- **Status:** Accepted

## Context

A caller may ask for a route, for `auto`, or for one model by its name. Routes have several models, so one can fail. The design did not say what happens when a caller names one model and
that model fails.

## Decision

The named model is asked first. If it cannot answer, the models of the team's default route follow, in the order of its strategy. The answer always says who gave it: in the
field `model`, in the headers `X-Tomato-Provider` and `X-Tomato-Model`, and with the number of models passed over in `X-Tomato-Fallback-Count`.

There is one limit. A named model that cannot use tools is not replaced when a request brings tools. That is a mistake in the request, it happens every time, and the caller is told.

## Alternatives considered

- **Only the named model.** Exactly what was asked for, but this is how one provider outage took customer support down for three hours. Most programs name a model because the SDK asks for one.
- **Refuse names of models, and allow only routes.** Clean, but then an existing program needs more than a new address.

## Consequences

- A comparison of two models must check the field `model` of each answer. The eval runner does that and throws away an answer by another model.
- If somebody needs one model or nothing, that will be a route with a single model.
