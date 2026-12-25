import Link from "next/link";

import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { KnowledgeBase, KnowledgeDocument } from "@/control-plane/schema";
import { stateOfDocument } from "@/words/knowledge";
import { day } from "@/words/times";

type Parts = { base: KnowledgeBase; documents: KnowledgeDocument[]; team: string };

export function Documents({ base, documents, team }: Parts) {
  if (documents.length === 0) {
    return (
      <Card title="Documents" isFlush>
        <NothingHere title="No document yet">Markdown, text, PDF and Word can be read.</NothingHere>
      </Card>
    );
  }
  const columns = base.is_combined ? ["Name", "Comes from"] : ["Name", "State", "Counts until", "Responsible"];
  return (
    <Card title="Documents" isFlush>
      <Table label="Documents" columns={[...columns, { name: "Found in 30 days", isNumber: true }]}>
        {documents.map((document) => (
          <Row key={document.id}>
            <Cell isWide>
              {base.is_combined ? (
                <span className="font-medium">{document.name}</span>
              ) : (
                <Link
                  href={`/teams/${team}/knowledge/${base.id}/${document.id}`}
                  prefetch={false}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {document.name}
                </Link>
              )}
            </Cell>
            {base.is_combined ? (
              <Cell>{document.base}</Cell>
            ) : (
              <>
                <Cell>
                  <Badge tone={stateOfDocument(document).tone}>{stateOfDocument(document).word}</Badge>{" "}
                  {document.failed > 0 && <Badge tone="bad">could not be read</Badge>}
                </Cell>
                <Cell>{document.valid_until ? day(document.valid_until) : "no end"}</Cell>
                <Cell>{document.responsible ?? "nobody"}</Cell>
              </>
            )}
            <Cell isNumber>{document.found}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}
