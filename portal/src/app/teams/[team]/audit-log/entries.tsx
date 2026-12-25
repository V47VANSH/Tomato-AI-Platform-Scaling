import Link from "next/link";

import { Badge } from "@/components/badge";
import { Cell, Row, Table } from "@/components/table";
import type { Entry } from "@/control-plane/schema";
import { actionName, actorOf, type Difference, differences, subjectOf } from "@/words/audit";
import { clock, day } from "@/words/times";

/** "team": of whom these are. Null: of the platform itself. */
export function Entries({ entries, team }: { entries: Entry[]; team: string | null }) {
  return (
    <Table label="Entries" columns={["When", "Who", "What", "Before and after"]}>
      {entries.map((entry) => (
        <Row key={entry.id}>
          <Cell>
            {day(entry.at)}
            <span className="text-muted block text-xs tabular-nums">
              {clock(entry.at, true)}, no. {entry.id}
            </span>
          </Cell>
          <Cell>
            {actorOf(entry)}
            {entry.on_behalf_of && <span className="text-muted block text-xs">for {entry.on_behalf_of}</span>}
          </Cell>
          <Cell>
            <span className="font-medium">{actionName(entry.action)}</span>{" "}
            {entry.outcome !== "done" && <Badge tone="warning">{entry.outcome}</Badge>}
            <span className="text-muted block text-xs">
              <Subject entry={entry} team={team} />
            </span>
          </Cell>
          <Cell isWide>
            <Changes list={differences(entry)} />
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

function Subject({ entry, team }: { entry: Entry; team: string | null }) {
  if (entry.entity === "traces" && team) {
    return (
      <Link href={`/teams/${team}/traces/${entry.entity_id}`} prefetch={false} className="underline underline-offset-2">
        Open the request
      </Link>
    );
  }
  return subjectOf(entry);
}

const FEW = 3;

function Changes({ list }: { list: Difference[] }) {
  const lines = (
    <ul className="grid gap-0.5 text-xs">
      {list.map(({ name, before, after }) => (
        <li key={name} className="min-w-48 break-words">
          <span className="text-muted">{name}: </span>
          {before !== null && <del className="text-muted">{before}</del>}
          {before !== null && after !== null && " → "}
          {after !== null && <ins className="no-underline">{after}</ins>}
        </li>
      ))}
    </ul>
  );
  if (list.length <= FEW) return lines;
  return (
    <details>
      <summary className="w-fit rounded text-xs">{list.length} values</summary>
      <div className="mt-1.5">{lines}</div>
    </details>
  );
}
