# 0053. Tools have a gateway of their own, and each one is approved, switched on and given to somebody

- **Version:** 1
- **Status:** Accepted

## Context

With tools a model can look something up or change something in another system. The Model Context Protocol (MCP) is the common language for this. Without us, each team would keep the keys of such servers itself, nobody would know which agent can do what, and a server could change what a tool does without anybody noticing.

## Decision

**A tool server is a thing like a model** ([0041](0041-one-way-to-give-access-v2.md)): one team owns it, and an access list says who may use it. Each tool in it is a thing too. So somebody can give a whole server, or a single tool.

**Programs reach all of them at `/mcp/{server}`** with the key that they have already. They see only the tools that they may use, with our own words for the model if somebody has written some. A server of another team looks like one that does not exist.

**A service of its own answers there** ([0011](0011-custom-models-and-mcp-v2.md)): calls of tools are slow and must not take the place of questions to models. It is the same program code, so a call takes the same steps: personal data makes it confidential, the data level of the server is checked, the policies "before a tool" and "after a tool" run, the requests per minute of the key count, and a trace is written.

**Only that service opens keys and connects to servers.** The control plane asks it to look what a server can do.

**Every tool begins switched off.** A team switches on what it needs and says what a call does in the world: read, change, destroy, or unknown. A second person, of the Platform team, sees the words that the model will read, and approves the server together with exactly these tools.

**An approval ends when the thing is another one:** the server changed the description or the arguments, or somebody here made a mark looser or wrote other words. What makes it stricter counts at once.

**A virtual server is a team's own choice of tools under one address**, each with a name of its own. It needs no approval, because it can only have tools that the team has. Whoever may use it gets all its tools.

**A refused call is an answer to the model**, in words, and not an error of the connection. So an agent can do something else.

## Alternatives considered

- **Serve tools in the gateway for models.** One program less, but a hundred slow calls would take the places of questions.
- **Trust what a server says about its tools.** The protocol itself warns against that. We show it, and a person decides.
- **Approve only the server.** Then a new tool that deletes things would be there one day, approved by nobody.
- **Hide personal data from tools**, as from models. A tool that looks for a customer needs the real telephone number. The data level decides which servers may get it.
- **Try again after a call that failed.** Nobody knows whether it did something, so that is for the agent or a person to decide.

## Consequences

- Each call opens a new connection to the server. That costs some milliseconds, and no two people ever share one.
- A policy that would hide something in the arguments refuses the call instead: a sign in place of a value would make the tool do something else.
- Tools that ask a question back during a call are not supported. The caller is told so.
- Budgets in rupees do not count tools. Only the requests per minute do, apart from those to models.
- A tool that needs a person for each call is refused, until people can approve calls.
- Servers that run as a program on somebody's own computer are not supported.
