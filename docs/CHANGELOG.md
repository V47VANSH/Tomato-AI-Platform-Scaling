# Change log

What changed in the documents and why, newest first. The rules are in
[Contributing](../CONTRIBUTING.md#the-documents-are-nearly-frozen). A new decision
record explains itself, so it needs no row here; a new version of one does.

| Date | Document | Version | What changed | Why |
|---|---|---|---|---|
| 26 December 2026 | `0027-customers-and-employees` | 2 | The agent runtime makes the pass of a customer, and not the control plane | Only the agent runtime accepts such a pass. If the control plane signed it too, one key would open the door for customers and for employees, and the gateways would have to tell the two apart (record 0067) |
| 25 December 2026 | `0043-anthropics-format` | 2 | Tokens from a provider's cache are charged at their own price | At the full price, a program such as Claude Code used up its budget several times too fast |
| 25 December 2026 | `0042-provider-accounts` | 2 | Accounts with Anthropic's format work | The gateway speaks this format now (record 0043), so the sentence that such accounts stay switched off was no longer true |
| 25 December 2026 | `0011-custom-models-and-mcp` | 2 | Models of one's own are now part of a provider account, which any team can add; the part about MCP stays | A custom model could only be added by the Platform team and had one model for each address, and a second account at the same provider needed a restart |
| 25 December 2026 | `0041-one-way-to-give-access` | 2 | Whoever asks for something that their own team knows, but that they may not use, reads that and where to ask for it. Only names of other teams look unknown | While building it became clear that a person who sees a model in the console and reads "unknown model" from the gateway looks for a mistake in their program, and does not ask for access |
| 25 December 2026 | `operations` | 2 | The size of the console | It was built and measured |
| 25 December 2026 | `database` | 3 | Applications, access lists and ended sessions in place of three separate lists; the columns that login, change requests and custom models got | One list answers who may use what (record 0041), and whoever looks into the database must find what is written here |
| 25 December 2026 | `architecture` | 4 | One way to manage everything, the menu that follows from it, and the console and the login as they were built | The design changed with record 0041, and the login and the console are built now: the document must not contradict them |
| 25 December 2026 | `product` | 2 | Requirements X9 to X20: access lists, applications, provider accounts, guardrail policies, limits, sign-in for each person, data levels and what running it needs | A comparison with TrueFoundry's console showed that it manages everything in one way, and that ours would only have listed features. Nothing that existed before was taken out |
| 25 December 2026 | `0024-identities-and-audit` | 2 | An application is a thing of its own, with an owner and an off switch, and no longer only a word on a key | Access can only be given to something that exists, and all keys of an application must stop together |
| 25 December 2026 | `0015-roles-and-permissions` | 2 | A role says what somebody may do. What they may do it with is in the access lists of record 0041 | Tools and knowledge per role covered two kinds of things. Models, routes, guardrails, prompts and agents need the same question answered, in the same way |
| 25 December 2026 | `0014-supabase-login` | 3 | Signing out ends the session here too, at the next click, and a new password ends all others | We check tokens ourselves, so a stolen copy of a session went on working for up to an hour after its owner had signed out |
| 25 December 2026 | `0014-supabase-login` | 2 | The Supabase project is in Sydney, not in Mumbai, and what follows from it | Supabase offered only Asia-Pacific and chose the place itself. A region cannot be changed later, and for login the distance does little harm |
| 25 December 2026 | `database` | 2 | The names in Redis, two tables of traces, the version of the settings, the list of allowed audit actions, and that the ingester only calls functions | The tables and names that were built differ from the first design in these points. Whoever looks into the databases must find what is written here |
| 25 December 2026 | `architecture` | 3 | Asking Redis again when it is only late, the folders that usage and traces needed, the second task of the ingester, and the privacy tests. The interface `Guard` is gone | Building stage 3 changed or completed these points, and the document must not contradict the code |
| 24 December 2026 | `architecture` | 2 | The gateway as it was built: time limits, retries, named models, the provider interface, folders, the proxy, and how settings travel | Building stage 2 changed or completed these points. Each has a decision record, 0029 to 0034, and the document must not contradict them |
| 21 December 2026 | `product` | 1 | First version. Joins the pages on users, demo and requirements | An outside reader needs the product in one place |
| 21 December 2026 | `architecture` | 1 | First version. Now also shows where files are, and holds the glossary | An outside reader needs the whole system in one place |
| 21 December 2026 | `database` | 1 | First version | The agreed starting design |
| 21 December 2026 | `operations` | 1 | First version. Joins the pages on operations and metrics | Targets, metrics and alerts describe the same numbers |
