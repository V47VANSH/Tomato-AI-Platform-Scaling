import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Finding, Findings } from "@/control-plane/schema";
import { describeFinding } from "@/words/checks";
import { count } from "@/words/numbers";

type Parts = { findings: Findings; policies: Record<string, string>; hasTeams: boolean };

/** How often each policy found something in the last seven days, and how often somebody said that it was wrong. */
export function WhatTheyFound({ findings: { found, false_alarms }, policies, hasTeams }: Parts) {
  const alarmsOf = ({ team_id, policy_id }: Finding) =>
    false_alarms.find((one) => one.team_id === team_id && one.policy_id === policy_id)?.marked ?? 0;
  const columns = [
    ...(hasTeams ? ["Team"] : []),
    "Policy",
    "What",
    { name: "Requests", isNumber: true },
    { name: "Marked as false alarm", isNumber: true },
  ];
  return (
    <Card
      title="What they found"
      about="In the last seven days. Many requests of a policy that only watches, and few false alarms: then it is time to switch it to work."
      isFlush
    >
      {found.length === 0 ? (
        <NothingHere title="Nothing was found" />
      ) : (
        <Table label="What they found" columns={columns}>
          {found.map((line) => (
            <Row key={[line.team_id, line.policy_id, line.kind, line.place, line.action].join()}>
              {hasTeams && <Cell>{line.team ?? "a team"}</Cell>}
              <Cell>{line.policy_id ? (policies[line.policy_id] ?? "a removed policy") : "Always checked"}</Cell>
              <Cell isWide>{describeFinding(line)}</Cell>
              <Cell isNumber>{count(line.requests)}</Cell>
              <Cell isNumber>{line.policy_id ? count(alarmsOf(line)) : "–"}</Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}
