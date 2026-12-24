import Link from "next/link";

import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Numbers, Overview } from "@/control-plane/schema";
import { count, duration, rupees, share } from "@/words/numbers";

const COLUMNS = ["Requests", "Error rate", "Delay, p95", "Tokens", "Spend"].map((name) => ({ name, isNumber: true }));

export function ByTeam({ overview, span }: { overview: Overview; span: string }) {
  return (
    <Card title="By team" about="The most expensive first." isFlush>
      {overview.teams.length === 0 ? (
        <NothingHere title="No team has asked anything in this time" />
      ) : (
        <Table label="By team" columns={["Team", ...COLUMNS, "Share of the spend"]}>
          {overview.teams.map((team) => (
            <Row key={team.team_id}>
              <Cell>
                <Link
                  href={`/teams/${team.team_id}/overview?span=${span}`}
                  prefetch={false}
                  className="font-medium hover:underline"
                >
                  {team.team}
                </Link>
              </Cell>
              <NumberCells of={team} />
              <Cell>
                <Bar part={team.spent_micro_inr} whole={overview.total.spent_micro_inr} />
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

export function ByModel({ overview }: { overview: Overview }) {
  return (
    <Card title="By model" about="The one that answered, which can be another than the one that was asked for." isFlush>
      {overview.models.length === 0 ? (
        <NothingHere title="No model has answered in this time" />
      ) : (
        <Table label="By model" columns={["Model", ...COLUMNS, "Share of the spend"]}>
          {overview.models.map((line) => (
            <Row key={line.model}>
              <Cell>
                {line.model ? (
                  <span className="font-medium">{line.model}</span>
                ) : (
                  <span className="text-muted">None: refused, or nobody answered</span>
                )}
              </Cell>
              <NumberCells of={line} />
              <Cell>
                <Bar part={line.spent_micro_inr} whole={overview.total.spent_micro_inr} />
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function NumberCells({ of: line }: { of: Numbers }) {
  return (
    <>
      <Cell isNumber>{count(line.requests)}</Cell>
      <Cell isNumber>{share(line.errors, line.requests)}</Cell>
      <Cell isNumber>{duration(line.p95_ms)}</Cell>
      <Cell isNumber>{count(line.tokens)}</Cell>
      <Cell isNumber>{rupees(line.spent_micro_inr)}</Cell>
    </>
  );
}

function Bar({ part, whole }: { part: number; whole: number }) {
  return (
    <div className="flex items-center gap-2">
      <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 w-28 rounded-full" aria-hidden="true">
        <rect width="100" height="6" fill="var(--raised)" />
        <rect width={whole ? (100 * part) / whole : 0} height="6" fill="var(--chart)" />
      </svg>
      <span className="text-muted text-xs tabular-nums">{share(part, whole)}</span>
    </div>
  );
}
