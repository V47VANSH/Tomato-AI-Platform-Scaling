import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Attempt } from "@/control-plane/schema";
import { duration } from "@/words/numbers";
import { judgeAttempt } from "@/words/traces";

/** Every model that was asked, one after the other. The bars share one line of time. */
export function Attempts({ attempts }: { attempts: Attempt[] }) {
  const whole = attempts.reduce((sum, attempt) => sum + attempt.latency_ms, 0);
  const begins = attempts.map((_, place) => attempts.slice(0, place).reduce((sum, one) => sum + one.latency_ms, 0));
  return (
    <Card title="Attempts" about="The models that were asked, in this order." isFlush>
      {attempts.length === 0 ? (
        <NothingHere title="No model was asked">
          The answer came from the cache, or a rule refused the request before.
        </NothingHere>
      ) : (
        <Table label="Attempts" columns={["#", "Model", "Result", { name: "Time", isNumber: true }, "When"]}>
          {attempts.map((attempt, place) => {
            const { word, tone } = judgeAttempt(attempt);
            return (
              <Row key={attempt.attempt_no}>
                <Cell>{attempt.attempt_no}</Cell>
                <Cell>
                  {attempt.model}
                  <span className="text-muted block text-xs">{attempt.provider}</span>
                </Cell>
                <Cell>
                  <span className="flex items-center gap-1">
                    <Badge tone={tone}>
                      {word}
                      {attempt.status_code !== null && attempt.outcome !== "success" && ` (${attempt.status_code})`}
                    </Badge>
                    {attempt.is_chaos && <Badge tone="info">failed on purpose, by a test</Badge>}
                    {attempt.breaker_state === "half_open" && <Badge>a trial after a rest</Badge>}
                  </span>
                </Cell>
                <Cell isNumber>{duration(attempt.latency_ms)}</Cell>
                <Cell>
                  <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="h-2 w-64" aria-hidden="true">
                    <rect width="100" height="8" fill="var(--raised)" />
                    <rect
                      x={whole ? (100 * begins[place]!) / whole : 0}
                      width={whole ? Math.max(0.5, (100 * attempt.latency_ms) / whole) : 0}
                      height="8"
                      fill={attempt.outcome === "success" ? "var(--chart)" : "var(--chart-bad)"}
                    />
                  </svg>
                </Cell>
              </Row>
            );
          })}
        </Table>
      )}
    </Card>
  );
}
