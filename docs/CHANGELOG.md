# Change log

What changed in the documents and why, newest first. The rules are in
[Contributing](../CONTRIBUTING.md#the-documents-are-nearly-frozen). A new decision
record explains itself, so it needs no row here; a new version of one does.

| Date | Document | Version | What changed | Why |
|---|---|---|---|---|
| 25 December 2026 | `0014-supabase-login` | 2 | The Supabase project is in Sydney, not in Mumbai, and what follows from it | Supabase offered only Asia-Pacific and chose the place itself. A region cannot be changed later, and for login the distance does little harm |
| 25 December 2026 | `database` | 2 | The names in Redis, two tables of traces, the version of the settings, the list of allowed audit actions, and that the ingester only calls functions | The tables and names that were built differ from the first design in these points. Whoever looks into the databases must find what is written here |
| 25 December 2026 | `architecture` | 3 | Asking Redis again when it is only late, the folders that usage and traces needed, the second task of the ingester, and the privacy tests. The interface `Guard` is gone | Building stage 3 changed or completed these points, and the document must not contradict the code |
| 24 December 2026 | `architecture` | 2 | The gateway as it was built: time limits, retries, named models, the provider interface, folders, the proxy, and how settings travel | Building stage 2 changed or completed these points. Each has a decision record, 0029 to 0034, and the document must not contradict them |
| 21 December 2026 | `product` | 1 | First version. Joins the pages on users, demo and requirements | An outside reader needs the product in one place |
| 21 December 2026 | `architecture` | 1 | First version. Now also shows where files are, and holds the glossary | An outside reader needs the whole system in one place |
| 21 December 2026 | `database` | 1 | First version | The agreed starting design |
| 21 December 2026 | `operations` | 1 | First version. Joins the pages on operations and metrics | Targets, metrics and alerts describe the same numbers |
