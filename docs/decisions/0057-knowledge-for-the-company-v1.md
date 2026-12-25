# 0057. Knowledge for the whole company, where a second person approves each new version

- **Version:** 1
- **Status:** Accepted. Replaces in [0017](0017-managed-knowledge-v1.md): that a base is only for its own team, only Markdown and text, and that a changed document counts at once

## Context

Rules of a company are written once and needed everywhere. If each team copies the travel policy into its own agent, half of them answer from an old one. And whoever can change a document changes what every agent says.

## Decision

**A knowledge base is a thing like a model** ([0041](0041-one-way-to-give-access-v2.md)): one team owns it, and an access list says who may search in it, up to everybody. A **combined** base is a team's own choice of documents from several. If the team loses one of those bases, its documents are gone there too.

**A document never changes; it gets versions.** A new one is read, compared with the old one, and counts when a second person of the team has approved it. It can have a first and a last day. The database refuses that somebody approves their own upload.

**Whoever approves sees** what is different, personal data and sentences that try to give orders to a model, and which **saved questions** would no longer find their document. A file with a password or a key in it is refused, because everybody who may search would get it.

**For programs a base is a tool server with the one tool `search`.** So agents, editors and our console reach it at `/mcp/{name}` with the key that they have, and access, data levels, policies, limits and traces are the same as for all other tools ([0053](0053-tool-servers-v1.md)). Behind it the agent runtime searches. It checks again whether the asking team has the base, in case a gateway makes a mistake.

**A search looks for meaning and for words,** and joins both lists. Meaning finds "my food was cold" in "refunds for temperature problems". Words find "rule 7.2". Our own small model `multilingual-e5-small` makes the numbers for the meaning, so no text leaves our house. [We compared it with the other candidate](../../platform/services/embedder/tests/comparison/README.md) of [0004](0004-local-embedding-model-v1.md): it finds more in Hindi and is as fast.

**Each passage has a short sign,** such as `[3f9a2c]`, with the document, the version and the heading. The model is asked to name it. So an answer can be followed to the sentence that it comes from.

**A file is read by a process of its own** with little memory, little time and no password. A PDF comes from outside, and one can be made to never end.

## Alternatives considered

- **An own address and an own protocol for searches.** It could return more than text. Every program would have to learn it, and every rule would have to be built a second time.
- **A new version counts at once.** Less work. One wrong upload would be in every answer within a second.
- **A document has access lists of its own.** Finer. Nobody could say any more what a base contains for whom. Whoever needs another circle of readers makes another base.
- **A separate database for vectors.** Faster with millions of passages. We have thousands, and in Postgres the text, its rights and its vectors change together or not at all.
- **A ready service that reads files,** such as Docling or Tika. Better with tables and scanned pages, and a gigabyte of memory and one more service. Text in pictures is not read here, and the console says so.

## Consequences

- A team needs two people who may edit knowledge.
- Every search compares the question with all passages of the base. That is exact, and quick up to some ten thousand passages. Then an index is needed, which finds a little less.
- Of a document that is not Markdown or Word, the headings are lost: a PDF only knows its pages.
- What people ask is kept for 90 days without personal data, so that the team sees what is missing.
- A search that finds nothing similar enough says so, in place of five passages about something else. The border was measured for this model, and another model needs another one.
