import Link from "next/link";

import { Badge } from "@/components/badge";
import { Cell, Row, Table } from "@/components/table";
import type { TraceLine } from "@/control-plane/schema";
import { count, duration, rupees } from "@/words/numbers";
import { clock, shortDay } from "@/words/times";
import { judge } from "@/words/traces";

const NUMBERS = ["Tokens", "Cost", "Took"].map((name) => ({ name, isNumber: true }));

export function Lines({ lines, withTeam }: { lines: TraceLine[]; withTeam: boolean }) {
  const columns = ["When", ...(withTeam ? ["Team"] : []), "Asked by", "Virtual model", "Model", "Result", ...NUMBERS];
  return (
    <Table label="Requests" columns={columns}>
      {lines.map((line) => (
        <Row key={line.request_id}>
          <Cell>
            <Link
              href={`/teams/${line.team_id}/traces/${line.request_id}`}
              prefetch={false}
              className="font-medium hover:underline"
            >
              {shortDay(line.started_at)}, {clock(line.started_at, true)}
            </Link>
          </Cell>
          {withTeam && <Cell>{line.team ?? <Unknown />}</Cell>}
          <Cell>
            {line.caller ?? <Unknown />}
            <span className="text-muted block text-xs">
              {line.application}, {line.environment}
            </span>
          </Cell>
          <Cell>{line.route}</Cell>
          <Cell>
            {line.served_model ?? <span className="text-muted">none</span>}
            {line.served_provider && <span className="text-muted block text-xs">{line.served_provider}</span>}
          </Cell>
          <Cell>
            <Result line={line} />
          </Cell>
          <Cell isNumber>
            {count(line.input_tokens)} + {count(line.output_tokens)}
          </Cell>
          <Cell isNumber>{rupees(line.cost_micro_inr)}</Cell>
          <Cell isNumber>
            {duration(line.total_ms)}
            {line.first_token_ms !== null && (
              <span className="text-muted block text-xs">first word {duration(line.first_token_ms)}</span>
            )}
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

export function Result({ line }: { line: TraceLine }) {
  const { word, tone } = judge(line);
  return (
    <span className="flex gap-1">
      <Badge tone={tone}>{word}</Badge>
      {line.fallback_count > 0 && <Badge tone="info">second model</Badge>}
      {line.cache_result.endsWith("_hit") && <Badge tone="info">cache</Badge>}
    </span>
  );
}

/** Its name is not there any more, or not for the eyes of whoever is looking. */
function Unknown() {
  return <span className="text-muted">not known</span>;
}
