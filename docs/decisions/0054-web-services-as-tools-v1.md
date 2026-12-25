# 0054. An ordinary web service becomes tools, from its OpenAPI document

- **Version:** 1
- **Status:** Accepted

## Context

Most systems of a company have an ordinary web API and no server for tools (MCP). Somebody would have to write and run one for each.

## Decision

**A team gives us the OpenAPI document of the service**, in JSON or YAML, version 3. Each address in it with its method becomes a tool. What reads begins as "reads", what removes as "destroys", all others as "changes".

**Everything after that is as with every other tool** ([0053](0053-tool-servers-v1.md)): off at first, approved one by one, given to somebody, with policies, data levels and traces. Callers see no difference.

**The arguments are the values in the path and behind the "?", and `body`.** The approval shows the method and the path. A new document changes only what is different in it, and what has changed waits for approval again.

**The gateway sends the call**, with the company's key, and never to another path than the approved one: a value fills one step of it, also if there is a "/" or ".." in it.

## Alternatives considered

- **Fetch the document from an address.** One step less for people, but the document could change at any time, and we would connect to one more place. Later perhaps.
- **Only web services as in [0049](0049-web-services-v1.md).** They are for programs that know the service. A model needs a description and the form of the arguments.
- **Hand the document to the gateway** and translate there. Then each gateway would have to read and check it, for every new setting.

## Consequences

- An operation that needs a file, a form, or a header from the caller is left out, and the console says which.
- A schema that contains itself is cut there, and one with more than 5,000 parts is left out. A page of YAML can describe something endless.
- At most a million letters and 200 tools for each document.
- A service with status 400 or more is an answer for the model, as a mistake, with the words of the service.
