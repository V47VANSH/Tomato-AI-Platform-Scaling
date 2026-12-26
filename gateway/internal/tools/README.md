# tools

The gateway for tools: one address for each server with tools ([decision](../../../docs/decisions/0053-tool-servers-v1.md)). It speaks the [Model Context Protocol](https://modelcontextprotocol.io) with the official library, to callers and to servers.

```
caller  ->  who are you?  ->  which tools may you use?  ->  the steps of a call  ->  the server
            auth               config                        pipeline/tool.go          outside.go
```

| File, in reading order | Job |
|---|---|
| `server.go` | The addresses, and who may enter. **Start here** |
| `door.go` | What one caller sees at one address, and what happens when they use a tool |
| `outside.go` | Connects to a server, with the company's key |
| `service.go` | The same for a tool that is an address of an ordinary web service ([decision](../../../docs/decisions/0054-web-services-as-tools-v1.md)) |
| `knowledge.go` | The same for our own documents, which the agent runtime searches ([decision](../../../docs/decisions/0057-knowledge-for-the-company-v1.md)) |
| `reports.go` | Our own server with tools, `tomato`: numbers of the platform for assistants, from the control plane ([decision](../../../docs/decisions/0068-numbers-for-assistants-v1.md)) |
| `signin.go` | A person signs in at a tool server with their own account, in three steps ([decision](../../../docs/decisions/0055-sign-in-per-person-v1.md)) |
| `signin_pages.go` | What such a place says about itself |
| `signin_for_console.go` | The addresses with which the control plane asks for these steps |
| `persons.go` | Finds the token of whoever is asking |
| `look.go` | For the control plane: what can this server do? |

| Address | Does |
|---|---|
| `/mcp/{server}` | The tools of a server, or of a virtual one |
| `/mcp/tomato` | Our own one. It opens only with a report key, which opens nothing else |
| `POST /internal/look` | See `look.go`. The proxy does not lead here |
| `GET /health`, `GET /ready` | As at the gateway for models |

## Worth knowing

- **Nobody shares a connection.** A server may remember things about one, so each call gets its own.
- **A refusal is a result.** The model reads it in words. Only a wrong key, a server that does not exist, and somebody without any tool there get an HTTP error.
- **Nothing is tried twice.** A call that failed may have done something.
- `door_test.go` runs the whole way: a program with the official library, our gateway, and the pretend shop.
