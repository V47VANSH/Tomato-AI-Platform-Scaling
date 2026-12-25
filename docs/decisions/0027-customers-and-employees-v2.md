# 0027. Customers use a separate chat, never the console

- **Version:** 2
- **Status:** Accepted

## Context

The refund agent serves customers, and the console is an internal company tool. The design had the
customer chat as a page inside the console, and described refunds and internal requests with one approval rule. Both blurred the line.

## Decision

- **The support chat is its own public page** with its own sign-in and no link to console pages. It is the example of what Tomato's customer app would contain.
- A customer is not a user of the platform: no console account, no role, no API key. In the demo they choose an invented customer. In real use Tomato's app has already signed them in.
- The chat's server uses an application key of the support team, made only for this use, to get a 5-minute **customer pass** from the agent runtime ([0067](0067-refunds-for-customers-v1.md)). The pass opens only that customer's own conversation and orders. The browser never sees a key.
- The chat and console share one Next.js project in `portal/`, with separate folders, layouts and sessions. Console code is not loaded in the chat.
- **Refunds:** the customer asks, the rules in code decide up to the limit, and above it one Manager or Admin of the support team decides. The result appears in the customer's chat.
- **Internal requests:** an employee asks for a bigger cap, a new tool, or a tool call through an agent they run themselves. Someone else must approve it.
- The chat is open to the internet, so it has limits per customer and per address, a daily budget, and a switch to close it.

## Alternatives considered

- **Chat inside the console**, as first planned. Handy for a demo, but it shows customers in an employee tool.
- **A separate project and deployment for the chat.** The cleanest separation, and the right choice for a real client. For one demo page it doubles the setup; the separate folder makes it easy to move out.
- **Give customers a fifth role.** Would put millions of customers in the same system as employees.

## Consequences

- Showing a conversation beside its trace now takes two windows. The console's Agent sessions page shows the trace.
- Tests check that a customer pass is refused everywhere in the console and control plane, and that an employee login is not accepted as a customer.
- [Who uses what](../product-v2.md) describes every user and the demo.
