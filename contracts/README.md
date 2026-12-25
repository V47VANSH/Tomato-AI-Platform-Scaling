# Contracts

Formats that more than one service, or the outside world, depends on. A change starts here, then moves to the code.

| File | Defines |
|---|---|
| [gateway.openapi.yaml](gateway.openapi.yaml) | The public gateway API, the evaluators' test hooks, headers and error codes |
| [control-plane.openapi.json](control-plane.openapi.json) | The API behind the console. A program writes it from the code of the control plane, and another one makes the console's client from it. Nobody edits it |
| [settings.v1.schema.json](settings.v1.schema.json) | The settings snapshot, from the control plane to every gateway. The [example](settings.v1.example.json) is used by the tests of both |
| [pass.v1.example.json](pass.v1.example.json) | A pass, with which somebody in the console asks the gateway without an API key. One language makes exactly this one, the other accepts it |
| [custom-model-addresses.json](custom-model-addresses.json) | Examples of where the server of a provider account may be and where not. The control plane and the gateway are tested with the same list |
| [events/usage.v1.schema.json](events/usage.v1.schema.json) | The usage record, from the gateway to the ingester. Must never be lost |
| [events/trace.v1.schema.json](events/trace.v1.schema.json) | The trace record, from the gateway to the ingester. May be dropped under extreme load |

An event version is never edited in a way that breaks a reader. A breaking change becomes `v2`, and the ingester reads
both until the old messages are gone.
