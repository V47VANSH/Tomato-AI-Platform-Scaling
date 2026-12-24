# portal (Next.js)

Two separate things in one project: the internal console for employees, and the public support chat for customers
([ADR 0027](../docs/decisions/0027-customers-and-employees-v1.md)).

The console is modelled on the TrueFoundry AI Gateway console and adapted for Tomato.

**Talks to:** the control plane only, from its server side, plus the gateway for the playground.
The chat talks to the agent runtime, with a customer pass.

**Must not:** load console code in the chat, hold a control-plane credential in the browser, or be the only place a permission is checked.

Pages: [architecture](../docs/architecture-v3.md#console-pages). Not implemented yet.
