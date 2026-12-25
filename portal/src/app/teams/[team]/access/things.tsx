import Link from "next/link";

import { Ask } from "@/app/teams/[team]/access/ask";
import { Badge } from "@/components/badge";
import { Cell, Row, Table } from "@/components/table";
import type { Application, Thing } from "@/control-plane/schema";
import { THINGS, until, whyMine } from "@/words/things";

/** What this person may use, why, and until when. */
export function MyThings({ team, things }: { team: string; things: Thing[] }) {
  return (
    <Table label="What you may use" columns={["Name", "Belongs to", "Why you may use it", "Until"]}>
      {things.map((thing) => (
        <Row key={thing.id}>
          <Cell>
            <Name team={team} thing={thing} />
          </Cell>
          <Cell>{thing.is_ours ? "this team" : thing.owner}</Cell>
          <Cell isWide>{whyMine(thing)}</Cell>
          <Cell>{until(thing.mine_until)}</Cell>
        </Row>
      ))}
    </Table>
  );
}

/** What exists, and is not for this person yet. */
export function OtherThings({ team, things, applications }: Parts) {
  return (
    <Table
      label="What you can ask for"
      columns={["Name", "Belongs to", "Who has it", { name: "Actions", isHidden: true }]}
    >
      {things.map((thing) => (
        <Row key={thing.id}>
          <Cell>
            <Name team={team} thing={thing} />
          </Cell>
          <Cell>{thing.is_ours ? "this team" : thing.owner}</Cell>
          <Cell isWide>{whoHasIt(thing)}</Cell>
          <Cell>
            <div className="flex justify-end">
              {thing.is_asked_for ? (
                <Badge tone="info">you asked for it</Badge>
              ) : (
                <Ask team={team} thing={thing} applications={applications} />
              )}
            </div>
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

type Parts = { team: string; things: Thing[]; applications: Application[] };

function whoHasIt(thing: Thing): string {
  if (!thing.is_on) return "Nobody now: it is switched off";
  if (thing.is_kept) return "Those in your team whom an admin chose";
  return thing.has_team ? "Your team" : "Nobody in your team, or only some";
}

function Name({ team, thing }: { team: string; thing: Thing }) {
  return (
    <>
      <Link
        href={`/teams/${team}/things/${thing.id}`}
        prefetch={false}
        className="font-mono font-medium underline-offset-4 hover:underline"
      >
        {thing.name}
      </Link>
      <span className="text-muted block text-xs">
        {THINGS[thing.kind].one}
        {thing.box && `, ${thing.box}`}
      </span>
    </>
  );
}
