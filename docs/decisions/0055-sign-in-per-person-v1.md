# 0055. At some tool servers everybody works with their own account

- **Version:** 1
- **Status:** Accepted

## Context

A shared key is right for the orders of a shop. For mails, tickets and documents it is wrong: everybody would see what the owner of the key may see, and the other side could not tell who did something.

## Decision

**A server has one of two ways in:** one key for everybody, or everybody signs in there themselves. Which one is part of what a second person approves, and it stays.

**People sign in once, in the console.** Their browser goes to that place, they allow it there, and come back. We never see a password. We get a token that ends after an hour or so, and one to renew it (OAuth 2.1 with PKCE, as the protocol for tools wants it).

**A call goes out with the token of the person whose key it is.** A key of an application stands for nobody, so it is refused, and the answer says why.

**The gateway for tools talks to the other side, the control plane keeps the result.** What it keeps is encrypted for one server, and only a gateway opens it. Only the person themselves can add or remove their sign-in. The admin of the team and the Platform team cannot.

**The control plane has a token renewed, one call after another.** Many places accept each renewal only once. If two gateways renewed at the same moment, the person would be signed out.

**Who we are there** we find out in this order: what the team typed in, a public page of our console that describes us, or a new name that we ask for.

## Alternatives considered

- **Send the tokens to the gateways with the settings.** Then every renewal of every person would be a new version of the settings for everybody.
- **Each program signs in itself.** Every person would do it once for each program, and the tokens would lie on their computers.
- **Let an application use the account of a person.** Easy, and then nobody could tell what a person did and what a program did.
- **The library of the protocol for the whole sign-in.** It does everything in one go and keeps the state in memory. We have several gateways, and minutes pass between the steps. We use the same steps, and the usual library only for the tokens.

## Consequences

- Without the control plane, a token is good for 30 more seconds. After that, such tools wait until it is back. All others go on.
- Whoever signs out in the console is out after 30 seconds at most. The other side still lists us as allowed, until the person removes us there.
- An agent that runs by itself cannot use such a server.
- A place that gives no proof of who began (PKCE with S256), or has no https, is refused.
