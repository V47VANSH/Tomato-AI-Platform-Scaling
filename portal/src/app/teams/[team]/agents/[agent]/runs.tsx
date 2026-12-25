import Link from "next/link";

import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { AgentRun } from "@/control-plane/schema";
import { BEGAN, RUNS } from "@/words/agents";
import { count, duration } from "@/words/numbers";
import { ago } from "@/words/times";

/** What it did last, whoever asked. Only whoever may read messages sees what was asked, and then without personal data. */
export function Runs({ path, runs }: { path: { team_id: string; agent_id: string }; runs: AgentRun[] }) {
  return (
    <Card title="What it did last" isFlush>
      {runs.length === 0 ? (
        <NothingHere title="Nothing yet" />
      ) : (
        <Table
          label="What it did last"
          columns={[
            "When",
            "Question",
            "How it went",
            { name: "Version", isNumber: true },
            { name: "Steps", isNumber: true },
            { name: "Tokens", isNumber: true },
            { name: "Time", isNumber: true },
          ]}
        >
          {runs.map((run) => (
            <Row key={run.id}>
              <Cell>
                <Link
                  href={`/teams/${path.team_id}/agents/${path.agent_id}/talk/${run.session_id}`}
                  prefetch={false}
                  className="underline underline-offset-4"
                >
                  {ago(run.created_at)}
                </Link>
              </Cell>
              <Cell isWide>
                <span className="line-clamp-2">
                  {run.question ?? <span className="text-muted">you may not read it</span>}
                </span>
                <span className="text-muted block text-xs">
                  {run.asked_by ? `${run.asked_by}, ` : run.began === "api" ? `${run.application}, ` : ""}
                  {BEGAN[run.began]}
                </span>
              </Cell>
              <Cell isWide>
                <Badge tone={RUNS[run.status].tone}>{RUNS[run.status].word}</Badge>
                {run.problem && <span className="text-muted block max-w-xs text-xs">{run.problem}</span>}
              </Cell>
              <Cell isNumber>{run.version}</Cell>
              <Cell isNumber>{count(run.steps)}</Cell>
              <Cell isNumber>{count(run.tokens)}</Cell>
              <Cell isNumber>{duration(run.worked_ms)}</Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}
