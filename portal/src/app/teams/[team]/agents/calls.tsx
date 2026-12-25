import Link from "next/link";

import { Card } from "@/components/card";
import type { Agent, AgentThing } from "@/control-plane/schema";
import { USABLE } from "@/words/agents";
import { THINGS } from "@/words/things";

const LINE = 36; // pixels from one name to the next
const WIDTH = 160; // of the lines between the two columns

/** Which live agent can use what: agents on the left, and a line to each thing on the right. */
export function WhoCallsWhat({ agents, team }: { agents: Agent[]; team: string }) {
  const callers = agents.filter((agent) => agent.uses.length > 0);
  if (callers.length === 0) return null;
  const things = sortedThings(callers);
  const height = Math.max(callers.length, things.length) * LINE;
  const middle = (place: number) => place * LINE + LINE / 2;
  return (
    <Card
      title="Who calls what"
      about="By the versions that are live. If something on the right changes, look at the agents on the left."
    >
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Agents, and lines to what they use">
        <div className="flex min-w-max">
          <Names>
            {callers.map((agent) => (
              <Link
                key={agent.id}
                href={`/teams/${team}/agents/${agent.id}`}
                prefetch={false}
                className="block truncate text-right font-medium underline-offset-4 hover:underline"
              >
                {agent.title}
                <span className="sr-only"> uses {agent.uses.map((thing) => thing.name).join(", ")}</span>
              </Link>
            ))}
          </Names>
          <svg width={WIDTH} height={height} className="text-accent shrink-0" aria-hidden="true">
            {callers.flatMap((agent, from) =>
              agent.uses.map((used) => {
                const to = things.findIndex((thing) => thing.id === used.id);
                const [y1, y2] = [middle(from), middle(to)];
                const path = `M8 ${y1} C ${WIDTH / 2} ${y1}, ${WIDTH / 2} ${y2}, ${WIDTH - 8} ${y2}`;
                return <path key={agent.id + used.id} d={path} fill="none" stroke="currentColor" strokeOpacity={0.6} />;
              }),
            )}
          </svg>
          <Names>
            {things.map((thing) => (
              <span key={thing.id} className="block truncate">
                <code>{thing.name}</code> <span className="text-muted text-xs">{THINGS[thing.kind].one}</span>
              </span>
            ))}
          </Names>
        </div>
      </div>
    </Card>
  );
}

function Names({ children }: { children: React.ReactNode[] }) {
  return (
    <ul className="grid max-w-xs content-start">
      {children.map((child, place) => (
        <li key={place} className="flex items-center" style={{ height: LINE }}>
          <span className="min-w-0 grow">{child}</span>
        </li>
      ))}
    </ul>
  );
}

function sortedThings(agents: Agent[]): AgentThing[] {
  const things = new Map(agents.flatMap((agent) => agent.uses).map((thing) => [thing.id, thing]));
  const groupOf = (thing: AgentThing) => USABLE.findIndex(({ kind }) => kind === thing.kind);
  return [...things.values()].sort((a, b) => groupOf(a) - groupOf(b) || a.name.localeCompare(b.name));
}
