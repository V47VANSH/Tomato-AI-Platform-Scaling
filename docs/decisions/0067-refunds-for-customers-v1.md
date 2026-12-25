# 0067. The refund agent asks, and rules in code decide

- **Version:** 1
- **Status:** Accepted

It fills in what [0027](0027-customers-and-employees-v2.md) says about refunds, and changes who makes the pass of a customer.

## Context

A customer writes in their own words, and a language model reads it. A model can be talked into anything, by the customer or by a text that it reads. Behind it is real money. So whatever the model says must not be enough for a refund.

## Decision

**The model only fills in a form:** the number of the order, the items, one of four problems (missing, wrong, cold, damaged), and a sentence. It never names an amount or a customer. The amount comes from the prices in the order, and the customer from the pass.

**Rules in code decide, in this order:**

| Rule | Usual value |
|---|---|
| The order belongs to this customer, was delivered, and that is not long ago | 2 days |
| None of the items has a refund that was paid, waits, or was refused by a person | One for each item |
| Nobody can approve more than this in the chat | ₹5,000 |
| For one order, paid at once up to | ₹500 |
| For one customer in 24 hours, paid at once up to | ₹1,000 |
| For one agent in 24 hours, paid at once up to | ₹20,000 |

Above one of the last three, a Manager or an Admin of the team decides, and the result appears in the chat. The database too refuses to pay more than the limit for one order without a person, so a mistake in our code is not enough either. Two requests at the same moment wait for each other.

**The Platform team sets the limits of a team.** Without them no agent of that team can serve customers, and only the Platform team can raise them.

**Serving customers is ticked in a version of an agent.** Only with a customer does it get the two tools for orders and refunds. It keeps no notes about customers, and an employee who tries it gets neither tool.

**The agent runtime makes and checks the pass of a customer.** The server of the chat has a key that is good for this only. It says who the customer is, and gets a pass for five minutes. Only the agent runtime ever accepts it, so no other service has to know that such passes exist, and the gateways cannot mistake it for the pass of an employee.

**The chat is open to the internet, so everything has an end:** 30 questions per customer in an hour, 20 visits per address in an hour, 2,000 visits in a day, and the budget of the team. Taking its limits away closes the chat.

## Alternatives considered

- **Write the limits into the instructions of the agent.** Nothing to build, and the first good story gets around them.
- **Let a person decide each refund.** Safe, and what customers wait for today. Most refunds are small.
- **Let the control plane make the pass,** as planned before. Then its signing key also opens the door for customers, and the gateways have to tell the two kinds apart. The runtime is the only one that needs it.
- **Ask a second model whether the first is right.** It reads the same story.

## Consequences

- The customers, orders and payments are invented. For a real client, reading orders and paying are the two places to connect.
- An honest customer with a cold meal for ₹600 waits for a person. That is the price of the limit.
- The rules cannot see whether the food was really cold. They only limit what a lie is worth.
- The wording of an answer differs from model to model. [Twelve conversations](../../tests/support/README.md) with real models check the refunds exactly, and the words only roughly.
