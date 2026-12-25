import { markFalseAlarm } from "@/app/teams/[team]/traces/[request]/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import type { Trace } from "@/control-plane/schema";
import { describeGuards } from "@/words/traces";

type Parts = { path: { team_id: string; request_id: string }; trace: Trace; mayJudge: boolean };

/** What policies did with this request. Whoever can read its text can say that one of them was wrong. */
export function PolicyFindings({ path, trace, mayJudge }: Parts) {
  const policies = new Map(
    trace.guardrail_actions.flatMap((found) =>
      found.policy_id ? [[String(found.policy_id), String(found.policy)] as const] : [],
    ),
  );
  if (policies.size === 0) return null;
  return (
    <Card
      title="What the policies did"
      about="A false alarm is counted on the page “Guardrails”, for whoever repairs it."
    >
      <ul className="grid gap-3">
        {[...policies].map(([id, name]) => {
          const isWrong = trace.false_alarms.includes(id);
          const found = trace.guardrail_actions.filter((one) => one.policy_id === id);
          return (
            <li key={id} className="flex flex-wrap items-center justify-between gap-3">
              <span>
                {describeGuards({ guardrail_actions: found })} {isWrong && <Badge tone="warning">false alarm</Badge>}
              </span>
              {mayJudge && (
                <FormDialog
                  open={isWrong ? "It was right" : "It was wrong here"}
                  of={name}
                  isSmall
                  title={isWrong ? "Take the mark away?" : `Was “${name}” wrong about this request?`}
                  about={isWrong ? undefined : "Nothing changes at once. The mark shows that the policy needs repair."}
                  change={markFalseAlarm.bind(null, path, id, !isWrong)}
                  submit={isWrong ? "Take it away" : "Mark as false alarm"}
                />
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
