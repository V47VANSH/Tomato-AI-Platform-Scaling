import type { Metadata } from "next";
import { notFound } from "next/navigation";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { Facts } from "@/components/facts";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights } from "@/control-plane/frame";
import type { Health } from "@/control-plane/schema";
import { duration, size } from "@/words/numbers";
import { moment } from "@/words/times";

export const metadata: Metadata = { title: "System health" };

/** The parts of the platform, and what does not work while one is away. */
const PARTS: Record<string, { name: string; without: string }> = {
  "gateway-1": { name: "Gateway 1", without: "The other gateway answers alone" },
  "gateway-2": { name: "Gateway 2", without: "The other gateway answers alone" },
  "tool-gateway": { name: "Gateway for tools", without: "No tool can be used. Models answer" },
  ingester: { name: "Ingester", without: "Costs and traces arrive later. None is lost" },
  "agent-runtime": { name: "Agents and knowledge", without: "No agent runs, and nobody can search in knowledge" },
  "eval-runner": { name: "Evaluations", without: "Comparisons wait. Everything else works" },
  embedder: { name: "Small model for search", without: "New documents wait, and nobody can search in knowledge" },
};

export default async function HealthPage({ params }: TeamPage) {
  const { team: id } = await params;
  const [{ team }, rights] = await Promise.all([readFrame(id), readPlatformRights()]);
  if (!team.is_platform || !rights.has("platform.settings.read")) notFound();
  const health = await look((await controlPlane()).GET("/api/platform/health"));
  const refused = health.redis.records_refused ?? 0;
  return (
    <>
      <PageHead
        title="System health"
        about="How the parts of the platform are at this moment, and how full they are."
      />
      {refused > 0 && (
        <Notice kind="bad">
          {refused} records of use were put aside, because the database does not accept them. Their cost is missing. The
          log of the ingester says why.
        </Notice>
      )}
      <Parts health={health} />
      <Card title="Where things are stored">
        <Facts
          facts={[
            ["Settings and costs", <Stored key="settings" {...health.settings_database} />],
            ["Traces", <Stored key="traces" {...health.traces_database} />],
            ["Redis, for limits", <StoredInRedis key="redis" {...health.redis} />],
            ["Costs on their way", String(health.redis.usage_waiting ?? "unknown")],
            ["Newest trace", health.newest_trace_at ? moment(health.newest_trace_at) : "none"],
          ]}
        />
      </Card>
    </>
  );
}

function Parts({ health }: { health: Health }) {
  return (
    <Card title="Programs" isFlush>
      <Table label="Programs" columns={["Name", "State", "Answered in", "Without it"]}>
        {health.parts.map(({ name, is_well, answered_ms }) => (
          <Row key={name}>
            <Cell isWide>{PARTS[name]?.name ?? name}</Cell>
            <Cell>
              <State isWell={is_well} isThere={answered_ms !== null} />
            </Cell>
            <Cell>{answered_ms === null ? "–" : duration(answered_ms)}</Cell>
            <Cell>{PARTS[name]?.without}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

function State({ isWell, isThere = false }: { isWell: boolean; isThere?: boolean }) {
  if (isWell) return <Badge tone="good">ready</Badge>;
  return isThere ? <Badge tone="warning">not ready</Badge> : <Badge tone="bad">no answer</Badge>;
}

function Stored({ is_well, size_bytes }: Health["settings_database"]) {
  return (
    <>
      <State isWell={is_well} /> {is_well && size(size_bytes)}
    </>
  );
}

function StoredInRedis({ is_well, used_bytes, most_bytes }: Health["redis"]) {
  return (
    <>
      <State isWell={is_well} /> {is_well && size(used_bytes)}
      {is_well && most_bytes !== null && most_bytes !== undefined && ` of ${size(most_bytes)}`}
    </>
  );
}
