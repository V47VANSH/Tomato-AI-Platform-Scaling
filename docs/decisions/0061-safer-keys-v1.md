# 0061. A key works only where it should, and is easy to replace

- **Version:** 1
- **Status:** Accepted

## Context

An API key is a secret that programs hold for a long time. It ends up in a log, a chat or an old laptop. Then three questions matter: does it work from there, how long does it still live, and how much trouble is it to replace?

## Decision

**An application can say from which networks its keys work.** The two gateways and the agent runtime check the address of each call. From anywhere else the answer is 403, and names the address, because whoever sets this up needs it. If nobody knows from where a call came, a key with networks does not work.

**A key can be renewed.** The console makes a new key that may do the same, and the old one goes on for up to seven days. Nothing stops while the new one is put into its place. A key is renewed once: after that, the new one is.

**The company sets rules for new keys:** the longest life for applications and for people, and whether somebody has to answer for an application before it gets a key. They count for keys that are made or renewed from now on.

**The database lets the end of a key only come nearer.** Also a mistake in our code cannot bring an old key back to life.

## Alternatives considered

- **A program renews its own key** with an address of the gateway. Comfortable. But whoever steals the key could then renew it as well, and keep the new one when the old one is revoked.
- **Check the network in the proxy.** It knows no keys, so it could only have one rule for everybody.
- **End all old keys when a rule becomes stricter.** Programs would stop at a moment that nobody chose.

## Consequences

- The address is only right if every call comes through our own proxy, which writes it down. A gateway that people reach directly must say so with `GATEWAY_BEHIND_PROXY=0`, and the agent runtime with `AGENT_RUNTIME_BEHIND_PROXY=0`.
- Behind another load balancer, all calls would seem to come from it. The deployment has to keep the address of the caller.
- Personal keys and passes of the console have no networks. They live for 90 days at most, or five minutes.
