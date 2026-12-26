import type { Metadata } from "next";
import Link from "next/link";

import { STRATEGIES } from "@/app/teams/[team]/routes/strategies";
import { Card } from "@/components/card";
import { Choices } from "@/components/choices";
import { NoRight } from "@/components/no-right";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { Comparison, Pair, RouteReport, Side } from "@/control-plane/schema";
import { oneOf, type Search } from "@/words/address";
import { count, duration, rupees, share } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Report of a virtual model" };

const SPANS = { day: "24 hours", week: "7 days", month: "30 days" };
const FEW = 100; // with fewer requests, two equal models can look different by chance

type Parts = { params: Promise<{ team: string; route: string }>; searchParams: Promise<Search> };

/** Which model of a route does best with real requests, and how one does that only gets copies. */
export default async function RoutePage({ params, searchParams }: Parts) {
  const [{ team: team_id, route: route_id }, search] = [await params, await searchParams];
  const [{ permissions }, platform] = await Promise.all([readFrame(team_id), readPlatformRights()]);
  if (!new Rights(permissions).has("usage.read") && !platform.has("platform.usage.read")) {
    return <NoRight needed="See usage, cost and traces" />;
  }
  const span = oneOf(search.span, ["week", "day", "month"]);
  const api = await controlPlane();
  const report = await look(
    api.GET("/api/teams/{team_id}/routes/{route_id}/report", {
      params: { path: { team_id, route_id }, query: { span } },
    }),
  );
  const here = `/teams/${team_id}/routes/${route_id}`;
  return (
    <>
      <PageHead
        title={`Models of ${report.route.name}`}
        about={
          <>
            {STRATEGIES[report.route.strategy].name}. Only requests of this team.{" "}
            <Link href={`/teams/${team_id}/routes`} prefetch={false} className="underline underline-offset-4">
              All virtual models
            </Link>
          </>
        }
        actions={
          <Choices
            label="Time"
            options={(["day", "week", "month"] as const).map((one) => ({
              name: SPANS[one],
              href: `${here}?span=${one}`,
              isChosen: one === span,
            }))}
          />
        }
      />
      <Shares report={report} />
      {(report.route.shadow || report.comparisons.length > 0) && <Copies comparisons={report.comparisons} />}
      {report.pairs.length > 0 && <Pairs team={team_id} pairs={report.pairs} />}
    </>
  );
}

const NUMBERS = ["Usual time", "95 of 100 within", "First word", "Cost of one", "Length of one"];
const asNumbers = (names: string[]) => names.map((name) => ({ name, isNumber: true }));

/** The cells of what both tables compare. */
function SideCells({ side }: { side: Side }) {
  return (
    <>
      <Cell isNumber>{share(side.failed, side.requests)}</Cell>
      <Cell isNumber>{duration(side.p50_ms)}</Cell>
      <Cell isNumber>{duration(side.p95_ms)}</Cell>
      <Cell isNumber>{duration(side.first_word_ms)}</Cell>
      <Cell isNumber>{rupees(side.micro_inr_each)}</Cell>
      <Cell isNumber>
        {side.output_tokens_each === null ? "–" : `${count(Math.round(side.output_tokens_each))} tokens`}
      </Cell>
    </>
  );
}

function Shares({ report: { shares, route, opinions } }: { report: RouteReport }) {
  const all = shares.reduce((sum, { requests }) => sum + requests, 0);
  const weights = route.targets.reduce((sum, { weight }) => sum + weight, 0);
  const isWeighted = route.strategy === "weighted";
  return (
    <Card
      title="Requests by the model that was asked first"
      about="A model that failed has its failure here, even if another one answered in its place. Answers from the cache are not counted."
      isFlush
    >
      {shares.length === 0 ? (
        <NothingHere title="No request in this time">
          Requests that name a model do not go through a virtual model.
        </NothingHere>
      ) : (
        <Table
          label="Requests by the model that was asked first"
          columns={[
            "Model",
            ...asNumbers([
              "Asked first",
              "Share",
              ...(isWeighted ? ["Planned"] : []),
              "Failed",
              ...NUMBERS,
              "Good answers",
            ]),
          ]}
        >
          {shares.map((one) => {
            const target = route.targets.find(({ model }) => model === one.model);
            const opinion = opinions.find(({ model }) => model === one.model);
            return (
              <Row key={one.model}>
                <Cell isWide>
                  <code>{one.model}</code>
                  {one.requests < FEW && <Few />}
                </Cell>
                <Cell isNumber>{count(one.requests)}</Cell>
                <Cell isNumber>{share(one.requests, all)}</Cell>
                {isWeighted && <Cell isNumber>{target ? share(target.weight, weights) : "not any more"}</Cell>}
                <SideCells side={one} />
                <Cell isNumber>
                  {opinion ? `${count(opinion.good)} of ${count(opinion.good + opinion.bad)}` : "nobody said"}
                </Cell>
              </Row>
            );
          })}
        </Table>
      )}
    </Card>
  );
}

function Copies({ comparisons }: { comparisons: Comparison[] }) {
  return (
    <Card
      title="The same questions, answered twice"
      about="The copy went out after the caller had the answer. When the gateway is busy, or little of a budget is left, there are fewer copies."
      isFlush
    >
      {comparisons.length === 0 ? (
        <NothingHere title="No copy in this time" />
      ) : (
        <Table
          label="The same questions, answered twice"
          columns={["Model", ...asNumbers(["Questions", "Failed", ...NUMBERS])]}
        >
          {comparisons.flatMap(({ model, shadow, live, copied }) => [
            <Row key={`${model} live ${shadow}`}>
              <Cell isWide>
                <code>{model}</code> <span className="text-muted">answered the callers</span>
                {live.requests < FEW && <Few />}
              </Cell>
              <Cell isNumber>{count(live.requests)}</Cell>
              <SideCells side={live} />
            </Row>,
            <Row key={`${model} copied ${shadow}`}>
              <Cell isWide>
                <code>{shadow}</code> <span className="text-muted">got the copies</span>
              </Cell>
              <Cell isNumber>{count(copied.requests)}</Cell>
              <SideCells side={copied} />
            </Row>,
          ])}
        </Table>
      )}
    </Card>
  );
}

function Few() {
  return <span className="text-muted block text-xs">fewer than {FEW} requests: this can be chance</span>;
}

function Pairs({ team, pairs }: { team: string; pairs: Pair[] }) {
  const link = (request: string, name: string) => (
    <Link href={`/teams/${team}/traces/${request}`} prefetch={false} className="font-mono underline underline-offset-4">
      {name}
    </Link>
  );
  return (
    <Card title="The newest questions with a copy" about="Open both to read what each model wrote." isFlush>
      <Table
        label="The newest questions with a copy"
        columns={["Asked", "Answer", ...asNumbers(["Time", "Cost"]), "Copy", ...asNumbers(["Its time", "Its cost"])]}
      >
        {pairs.map((pair) => (
          <Row key={pair.copy_id}>
            <Cell>{ago(pair.started_at)}</Cell>
            <Cell>{link(pair.request_id, pair.model)}</Cell>
            <Cell isNumber>{duration(pair.live_ms)}</Cell>
            <Cell isNumber>{rupees(pair.live_micro_inr)}</Cell>
            <Cell>
              {link(pair.copy_id, pair.shadow)} {pair.copy_error && <span className="text-muted">failed</span>}
            </Cell>
            <Cell isNumber>{duration(pair.copy_ms)}</Cell>
            <Cell isNumber>{rupees(pair.copy_micro_inr)}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}
