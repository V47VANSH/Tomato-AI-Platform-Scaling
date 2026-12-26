import Link from "next/link";

import { Card } from "@/components/card";
import { Facts } from "@/components/facts";
import { NothingHere } from "@/components/nothing-here";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { count, duration, rupees, share } from "@/words/numbers";
import { ago } from "@/words/times";

type Parts = { team: string; by: "model" | "route"; name: string };

/** What this team did with one model or virtual model in the last 30 days. */
export async function Usage({ team, by, name }: Parts) {
  const api = await controlPlane();
  const params = { path: { team_id: team }, query: { by, span: "month" as const } };
  const { lines } = await look(api.GET("/api/teams/{team_id}/numbers", { params }));
  const line = lines.find((one) => one.name === name);
  return (
    <Card
      title="Usage in the last 30 days"
      about="Only of this team."
      actions={
        <Link href={`/teams/${team}/numbers?by=${by}`} prefetch={false} className="underline underline-offset-4">
          Compare in Analytics
        </Link>
      }
    >
      {line ? (
        <Facts
          facts={[
            ["Requests", count(line.requests)],
            ["Failed", share(line.failed, line.requests)],
            ["Tokens", count(line.input_tokens + line.output_tokens)],
            ["Cost", rupees(line.cost_micro_inr)],
            ["Usual time", duration(line.average_ms)],
            ["Last used", ago(line.last_at)],
          ]}
        />
      ) : (
        <NothingHere title="Nobody has used it yet" />
      )}
    </Card>
  );
}
