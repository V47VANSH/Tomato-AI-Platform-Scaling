import { Use } from "@/app/teams/[team]/budgets/limits";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { Cell, Row, Table } from "@/components/table";
import type { OwnLimit } from "@/control-plane/schema";
import { describeAmounts } from "@/words/limits";

/** How much a person may use for themselves, and what is gone already. */
export function MyLimits({ limits }: { limits: OwnLimit[] }) {
  return (
    <Card title="How much you may use" about="For you alone. Keys of applications do not count." isFlush>
      <Table label="How much you may use" columns={["Name", "Limit", "You have used"]}>
        {limits.map((limit) => (
          <Row key={limit.id}>
            <Cell>
              <span className="font-medium">{limit.name}</span> {limit.is_companys && <Badge>company</Badge>}
            </Cell>
            <Cell isWide>{describeAmounts(limit)}</Cell>
            <Cell isWide>{limit.period === "minute" ? "–" : <Use of={limit} used={limit} />}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}
