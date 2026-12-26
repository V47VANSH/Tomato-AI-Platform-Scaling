import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { Choices } from "@/components/choices";
import { DownloadLink } from "@/components/download-link";
import { NoRight } from "@/components/no-right";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { NumberLine, OpinionsOfAModel } from "@/control-plane/schema";
import { oneOf, type Search, withSearch } from "@/words/address";
import { count, duration, rupees, share } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Analytics" };

const SPANS = { day: "24 hours", week: "7 days", month: "30 days" };
const WAYS = {
  model: { name: "Models", empty: "no model answered" },
  route: { name: "Virtual models", empty: "none" },
  tool: { name: "MCP tools", empty: "none" },
  application: { name: "Applications", empty: "none" },
  agent: { name: "Agents", empty: "none" },
  person: { name: "People", empty: "somebody who left" },
  team: { name: "Teams", empty: "a team that is gone" },
};
type Way = keyof typeof WAYS;

/** The same use, sorted by whatever somebody wants to compare. */
export default async function NumbersPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const [{ team: id }, search] = [await params, await searchParams];
  const [{ team, permissions }, platform] = await Promise.all([readFrame(id), readPlatformRights()]);
  const isForAll = team.is_platform && platform.has("platform.usage.read");
  if (!isForAll && !new Rights(permissions).has("usage.read") && !platform.has("platform.usage.read")) {
    return <NoRight needed="See usage, cost and traces" />;
  }
  const ways = (Object.keys(WAYS) as Way[]).filter((way) => way !== "team" || isForAll);
  const by = oneOf(search.by, ["model", ...ways]);
  const span = oneOf(search.span, ["month", "day", "week"]);
  const query = { by, span };
  const api = await controlPlane();
  const { lines } = await look(
    isForAll
      ? api.GET("/api/platform/numbers", { params: { query } })
      : api.GET("/api/teams/{team_id}/numbers", { params: { path: { team_id: id }, query } }),
  );
  const opinions =
    by === "model" && !isForAll
      ? await look(api.GET("/api/teams/{team_id}/opinions", { params: { path: { team_id: id }, query: { span } } }))
      : [];
  const here = `/teams/${id}/numbers`;
  const link = (changes: Search) => withSearch(here, search, changes as Record<string, string>);
  const file = withSearch(`/teams/${id}/downloads/${isForAll ? "numbers-of-all" : "numbers"}`, {}, query);
  return (
    <>
      <PageHead
        title="Analytics"
        about={
          isForAll ? "All teams together, without any text." : `Who and what ${team.name} uses, and what it costs.`
        }
        actions={
          <>
            <Choices
              label="Time"
              options={(["day", "week", "month"] as const).map((one) => ({
                name: SPANS[one],
                href: link({ span: one }),
                isChosen: one === span,
              }))}
            />
            <DownloadLink href={file} />
          </>
        }
      />
      <Choices
        label="Sorted by"
        options={ways.map((way) => ({ name: WAYS[way].name, href: link({ by: way }), isChosen: way === by }))}
      />
      <Card title={WAYS[by].name} isFlush>
        {lines.length === 0 ? (
          <NothingHere title="Nothing in this time" />
        ) : by === "tool" ? (
          <Tools lines={lines} />
        ) : (
          <Questions lines={lines} by={by} />
        )}
      </Card>
      {opinions.length > 0 && <Opinions of={opinions} />}
    </>
  );
}

function Opinions({ of: models }: { of: OpinionsOfAModel[] }) {
  const numbers = ["Good", "Not good", "Share of good"].map((name) => ({ name, isNumber: true }));
  return (
    <Card title="What people thought of the answers" about="They say it on the page of a request." isFlush>
      <Table label="What people thought of the answers" columns={["Model", ...numbers]}>
        {models.map(({ model, good, bad }) => (
          <Row key={model}>
            <Cell isWide>{model}</Cell>
            <Cell isNumber>{count(good)}</Cell>
            <Cell isNumber>{count(bad)}</Cell>
            <Cell isNumber>{share(good, good + bad)}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

function Tools({ lines }: { lines: NumberLine[] }) {
  const numbers = ["Calls", "Refused", "Failed", "Usual time"];
  return (
    <Table label="Tools" columns={["Name", ...numbers.map((name) => ({ name, isNumber: true })), "Last used"]}>
      {lines.map((line) => (
        <Row key={line.name}>
          <Cell isWide>
            <code>{line.name}</code>
          </Cell>
          <Cell isNumber>{count(line.requests)}</Cell>
          <Cell isNumber>{count(line.refused)}</Cell>
          <Cell isNumber>{share(line.failed, line.requests)}</Cell>
          <Cell isNumber>{duration(line.average_ms)}</Cell>
          <Cell>{ago(line.last_at)}</Cell>
        </Row>
      ))}
    </Table>
  );
}

function Questions({ lines, by }: { lines: NumberLine[]; by: Way }) {
  const areCallers = by === "application" || by === "agent" || by === "person" || by === "team";
  const numbers = [
    "Requests",
    ...(areCallers ? ["Calls of tools"] : []),
    "Refused",
    "Failed",
    "Tokens",
    "Cost",
    "Usual time",
  ];
  return (
    <Table label={WAYS[by].name} columns={["Name", ...numbers.map((name) => ({ name, isNumber: true })), "Last used"]}>
      {lines.map((line, place) => (
        <Row key={line.name ?? `none-${place}`}>
          <Cell isWide>{line.name ?? <span className="text-muted">{WAYS[by].empty}</span>}</Cell>
          <Cell isNumber>{count(line.requests)}</Cell>
          {areCallers && <Cell isNumber>{count(line.tool_calls)}</Cell>}
          <Cell isNumber>{count(line.refused)}</Cell>
          <Cell isNumber>{share(line.failed, line.requests + line.tool_calls)}</Cell>
          <Cell isNumber>{count(line.input_tokens + line.output_tokens)}</Cell>
          <Cell isNumber>{rupees(line.cost_micro_inr)}</Cell>
          <Cell isNumber>{duration(line.average_ms)}</Cell>
          <Cell>{ago(line.last_at)}</Cell>
        </Row>
      ))}
    </Table>
  );
}
