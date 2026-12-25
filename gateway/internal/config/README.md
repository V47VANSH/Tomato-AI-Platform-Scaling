# config

Holds the settings that the control plane prepares, ready to be looked up. A request finds its key, team, route and models here without waiting for anybody.

| File, in reading order | Job |
|---|---|
| `document.go` | The settings as they travel, field by field as in the [contract](../../../contracts/settings.v1.schema.json) |
| `settings.go` | The same, ready for use: what a key, a team, a route and a model are |
| `prepare.go` | Turns the first into the second, and refuses what does not fit together |
| `data_levels.go` | How sensitive a request is, and which models may get it |
| `rules.go` | What a route says about one of its models, and which requests may have it |
| `policies.go` | Which checks run for a request, and what happens when they find something ([decision](../../../docs/decisions/0050-guardrail-groups-and-policies-v1.md)) |
| `limits.go` | Which limits count for a request, and for whom ([decision](../../../docs/decisions/0052-limits-and-alerts-v1.md)) |
| `tool_rules.go` | Which calls of tools wait for a person, and which never happen ([decision](../../../docs/decisions/0056-approval-of-calls-v1.md)) |
| `credentials.go` | Finds the key of a provider: in our environment, or encrypted in the settings |
| `store.go` | Holds the newest settings, and gets newer ones |
| `keep_current.go` | Asks for newer ones after a message, and every ten seconds |
| `copies.go` | The copies in Redis and on disk, for a start while the control plane is down |
| `control_plane.go` | Asks the control plane for settings |
| `test_teams.go` | Asks it for a team, for the evaluators' test hook |

## Worth knowing

- **Settings never change. They are replaced.** A request takes one version at its beginning and keeps it to its end.
- **An unknown key asks for newer settings first**, because it may have been made a moment ago ([decision](../../../docs/decisions/0031-one-settings-version-v1.md)).
- **A copy is only for a gateway without settings.** The control plane comes first, then Redis, then our disk ([decision](../../../docs/decisions/0033-copies-of-the-settings-v1.md)).
- **"I could not check" is not "wrong".** `FindKey` returns an error for the first and an empty key for the second.
- **A provider without a key in our environment is switched off**, together with its models. The rest works. The same holds for a custom model whose key cannot be opened.
- **A custom model that nobody has approved yet** is in the settings, but only the Platform team may ask it. `Team.MayUse` decides that.

The tests use the example of the contract, and so do those of the control plane. If the two ever disagree about a field, one of them fails.
