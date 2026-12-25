# 0042. Provider accounts are added in the console, by any team

- **Version:** 1
- **Status:** Accepted

## Context

Until now a provider came from a file of the installation, with its key in a variable of the server. A second account at the same provider, or a new provider, needed a change to that file and a restart. The
console could only add a "custom model": one address with one model, prepared by the Platform team and then open to every team ([0011](../../decisions/0011-custom-models-and-mcp-v2.md)).

That does not fit 40 teams. A team can have its own contract with a provider, its own free credit or its own server, and its costs and limits should not be mixed with those of others.

## Decision

**An account is an address, a key, and the models behind it.** It belongs to one team. The same provider can have any number of accounts, each with a name of its own. A custom model is no longer something
special: it is a model of an account at a server that we do not know.

**The console knows 20 providers**, with their addresses, common models and prices, so that nobody has to look them up. They are in `catalog/known.toml`. Everything can also be typed in by hand.

**A second person approves.** Somebody of the team prepares the account and asks. Somebody else, of the Platform team, sees the address, the kind of data, and each model with its price, and decides. Before
that no gateway knows the account. The one exception: the Platform team can try its own accounts, because somebody has to find out whether they work.

**What was approved stays as it was.** The address, the format, the name and the models of an approved account cannot be changed, also not by the database user of the console, because a rule in the database
refuses it. Otherwise somebody could have a harmless server approved and then put another address in its place. A key can be replaced at any time. A model that is added later waits for its own approval. The
Platform team can take an approval back, and within a second nobody can use the account.

**An approved account is a thing with an access list** ([0041](../../decisions/0041-one-way-to-give-access-v2.md)). The team that owns it has it, and can give the whole account or single models to others.

**The name of a model begins with its account:** `groq/gpt-oss-120b` for an account of the Platform team, `refunds-openai/gpt-6-luna` for one of the team `refunds`. So two teams can add the same model without a
conflict, and whoever reads a trace sees whose account was used. An account cannot have the name of a team, and a team not that of an account.

**An account says which data may be sent there:** public, internal, confidential or restricted. Before the approval the team says it, and the second person sees it. After it, only the Platform team can change it.
This record only stores and shows the level. That a gateway keeps a request with more sensitive data away from the account is a part of the rules for routes, and is not built yet.

**OpenAI's format or Anthropic's.** An account says how its server wants to be asked. Until the gateway can speak Anthropic's format, it keeps such accounts switched off, because asking in the wrong format would only fail.

**Keys and extra headers** are encrypted and bound to the address, so a stolen row is useless for another address. Nobody can read them again. The names of the headers can be seen, because they explain what an
account does.

## Alternatives considered

- **Accounts only for the Platform team.** Simpler, and then 40 teams wait for one team, with keys sent around in chats.
- **No second person for well-known providers.** Faster. But it is about where customers' messages go and who pays, and that is not different for a known name.
- **Every name begins with the team, also for the Platform team.** More regular, but `platform-groq/gpt-oss-120b` in every example of 40 teams, for no gain.
- **Read the models from the provider's own list.** Most providers list names, and none of them prices, abilities or the longest input. Without a price there is no budget.

## Consequences

- An account of a team costs that team's money at the provider, and is still counted in its budget here: the budget is about use, not about invoices.
- Prices in the list are a start and get old. The approver sees where each one comes from, and a new price can be added at any time without changing old costs.
- Accounts are switched off and never deleted, because traces and costs name them.
- Who may add accounts and who may look after approved ones are two rights ([0015](../../decisions/0015-roles-and-permissions-v2.md)): `accounts.prepare` for managers and admins, `accounts.manage` for admins.
- An account is one row more in the settings of every gateway, also when only one team uses it. With 40 teams and five accounts each that is 200 rows.
