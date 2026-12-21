# 0018. Agents are saved configurations; risky actions wait for a person

- **Version:** 1
- **Status:** Accepted

## Context

Teams should be able to make their own agents. The refund agent (M8) must also be safe: it reads orders and moves money.

## Decision

**A custom agent is configuration, not uploaded code:** instructions from the prompt registry, a model or route with its settings,
individually chosen MCP tools with an approval rule each, knowledge bases, and limits on steps, time and cost. Every save makes a
new version; one version is live and an older one can be made live again. An agent can be tested in the console and called
through its own API address. This follows what [TrueFoundry offers](https://www.truefoundry.com/docs/agent-platform/agent-harness/overview). One `agent-runtime` service runs all of them, and every model call goes through the gateway with the agent's own
team key. The refund agent is the first such configuration.

Limits are enforced by the runtime, never by the prompt:

1. **Tools:** an agent may use a tool only if its team is granted that server, its role includes the tool *and* the agent has it selected. When it acts for a colleague, that person's role must include it too. Checked when saved and at every call.
2. **Customer:** the customer id comes from the signed session. Tools do not accept one from the model, so asking about someone else's order returns "not found".
3. **Money:** a refund above ₹500 is stored as `waiting_approval`. The customer asked for it in the chat; one Manager or Admin of the support team decides in the console, and the chat shows the result. The limit is a setting and a proposed default. Above it sits a hard ceiling that nobody can approve.
4. **Approval for tools in general:** read-only tools run freely. Tools that change something, and tools whose MCP server does not say, wait for a person unless a team admin chooses otherwise. An approval covers one call with exactly those arguments and expires.
5. **Repeats:** a refund is unique per order item and request, so a repeated call cannot pay twice.
6. **Runaway loops:** maximum steps, time and cost per run.

## Alternatives considered

- **Teams upload agent code.** Most flexible, but running other people's code safely is a product of its own.
- **Tell the model its limits in the prompt.** A clever message can talk it out of them.
- **Build only a fixed refund agent.** Fastest. We still build its tools first, directly in code, so M8 does not wait for the MCP gateway.

## Consequences

- The approval decision and its author are in the audit log, saved in the same transaction as the refund ([0026](0026-logging-and-tracking-v1.md)). If two people decide at once, only the first counts.
- Several refunds just under the limit could avoid approval, so running totals apply too: per order in total, and per customer and per agent over 24 hours. Passing one sends the refund to a person. The amounts are business choices; no company we found publishes its own.
- In [published tests](https://arxiv.org/pdf/2603.15714) instructions hidden in content succeeded in 0.5% to 8.5% of attempts, depending on the model. This is why the limits are in code.
- An agent needs a usable key, so its key is stored encrypted, unlike team keys, which are only hashed.
