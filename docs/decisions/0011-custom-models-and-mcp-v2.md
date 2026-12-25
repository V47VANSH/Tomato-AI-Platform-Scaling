# 0011. Models of one's own use the normal pipeline; MCP gets its own service

- **Version:** 2
- **Status:** Accepted

## Context

Teams need to add their own models and tools, as they can in TrueFoundry's console.

## Decision

- A model of one's own is a model in a provider account, like every other ([0042](0042-provider-accounts-v1.md)). Budgets, guardrails, traces and fallback apply with no special case.
- MCP registry, access and virtual servers live in a separate `mcp-gateway` service that uses the same team keys. It is written in Go and shares the gateway's code for keys, permissions and redaction ([0002](0002-go-python-typescript-v1.md)).
- The platform's own MCP server is the first entry in that registry.
- Tools can be switched on or off one by one, tried from the console and given a clearer description for the model.
- New tools from a server start switched off, and a tool whose definition changes is switched off until a person looks at it. A trusted server could otherwise change what a tool does without anyone noticing.
- An ordinary HTTP API can be imported from its OpenAPI document and used as MCP tools.

## Alternatives considered

- **MCP inside the LLM gateway's program.** One address, but tool calls can take minutes and would share resources with LLM traffic.
- **Registry as a list only.** Quick, but it controls nothing.

## Consequences

- Admins can enter addresses, which is a server-side request forgery risk. Addresses are checked when saved and when used.
- We follow the [July 2026 MCP version](https://modelcontextprotocol.io/specification/2026-07-28/changelog), which has no sessions, so any copy of our gateway can answer any request. Many existing servers still use the older handshake. The [official Go library](https://github.com/modelcontextprotocol/go-sdk) lists support for both; an experiment confirms it.
- First version: remote servers over streamable HTTP with no auth or a static token. Per-user OAuth is out of scope.
