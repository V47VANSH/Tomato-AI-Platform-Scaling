# 0017. Knowledge bases owned by teams, searched as a tool

- **Version:** 1
- **Status:** Accepted

## Context

The refund agent needs the refund policy, and other teams will want to give their agents documents too. RAG means finding relevant passages in our documents and giving them to the model with the question. It is not in the brief.

## Decision

- A knowledge base belongs to one team and holds documents. The first version accepts Markdown and plain text, up to 1 MB each.
- A background job splits each document by heading into passages of at most 400 tokens and stores a vector for each, using our own embedder. The document shows `queued`, `ready` or `failed` with the reason.
- An agent searches through a `search_knowledge` tool. The tool adds the team and the agent's allowed knowledge bases to the query itself; the model cannot name or widen them.
- Search combines meaning and keywords, so exact terms such as a policy number are found too.
- The console can test a search and shows which passages match and why, before any agent uses them.
- Uploading a changed document indexes only that document. The old passages serve until the new ones are ready.
- Answers cite passages. The runtime removes any citation that was not in the search results.
- Document text is untrusted input. A sentence in a document can influence wording, but permissions are enforced in code.

## Alternatives considered

- **Paste the whole policy into the prompt.** Best for one short document, and useless for a growing library.
- **TrueFoundry's open-source Cognita.** It covers collections, parsers and incremental indexing, but [its repository was archived in November 2026](https://github.com/truefoundry/cognita).
- **A RAG framework.** Many features, but hides the isolation rules we must be able to explain.
- **PDF and Word files now.** Extraction quality varies a lot. Added after the text path works.

## Consequences

- The refund policy is the first knowledge base and proves the feature.
- Deleting a document deletes its passages in the same transaction.
- Changing the embedding model means re-indexing, so each passage records which model made it.
