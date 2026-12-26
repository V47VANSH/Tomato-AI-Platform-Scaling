import type { Metadata } from "next";

import { Waiting } from "@/app/teams/[team]/change-requests/waiting";
import { ByModel, ByTeam } from "@/app/teams/[team]/overview/tables";
import { FirstSteps } from "@/app/teams/[team]/overview/first-steps";
import { nameSteps } from "@/app/teams/[team]/overview/steps";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { AdminsFromThePlatform } from "@/components/admins-from-the-platform";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { TimeChart } from "@/components/charts/time-chart";
import { Choices } from "@/components/choices";
import { Tile } from "@/components/metric";
import { NoRight } from "@/components/no-right";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { Overview } from "@/control-plane/schema";
import { oneOf, type Search, withSearch } from "@/words/address";
import { count, duration, rupees, share } from "@/words/numbers";

export const metadata: Metadata = { title: "Overview" };

const SPANS = { day: "24 hours", hour: "1 hour", week: "7 days", month: "30 days" };
type Span = keyof typeof SPANS;
const IN_ORDER: Span[] = ["hour", "day", "week", "month"];

export default async function OverviewPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const [{ team: id }, search] = [await params, await searchParams];
  const [frame, platform] = await Promise.all([readFrame(id), readPlatformRights()]);
  const { team, permissions } = frame;
  const isForAll = team.is_platform && platform.has("platform.usage.read");
  if (!isForAll && !new Rights(permissions).has("usage.read") && !platform.has("platform.usage.read")) {
    return <NoRight needed="See usage, cost and traces" />;
  }

  const span = oneOf(search.span, ["day", "hour", "week", "month"]);
  const areTests = isForAll && search.tests === "1";
  const overview = await readOverview(id, span, isForAll, areTests);
  const link = (changes: Search) => withSearch(`/teams/${id}/overview`, search, changes as Record<string, string>);
  return (
    <>
      <AdminsFromThePlatform frame={frame} />
      {team.is_platform && platform.has("platform.settings.read") && <Waiting team={id} />}
      <PageHead
        title="Overview"
        about={isForAll ? "All teams together." : `What ${team.name} asked, what it cost, and how it went.`}
        actions={
          <>
            <ButtonLink href={`/teams/${id}/start`}>The hot path</ButtonLink>
            {isForAll && (
              <Choices
                label="Which teams"
                options={[
                  { name: "Teams", href: link({ tests: undefined }), isChosen: !areTests },
                  { name: "Teams of tests", href: link({ tests: "1" }), isChosen: areTests },
                ]}
              />
            )}
            <Choices
              label="Time"
              options={IN_ORDER.map((one) => ({ name: SPANS[one], href: link({ span: one }), isChosen: one === span }))}
            />
          </>
        }
      />
      {!overview.has_traces && (
        <Notice kind="warning">
          The database with the traces does not answer. Money and tokens are complete, everything else is missing.
          Requests are still answered.
        </Notice>
      )}
      {!isForAll && overview.has_traces && overview.total.requests === 0 && <FirstSteps team={id} />}
      <Tiles overview={overview} />
      <Charts overview={overview} />
      {isForAll && <ByTeam overview={overview} span={span} />}
      <ByModel overview={overview} />
    </>
  );
}

async function readOverview(team: string, span: Span, isForAll: boolean, areTests: boolean): Promise<Overview> {
  const api = await controlPlane();
  if (isForAll) {
    return look(api.GET("/api/platform/overview", { params: { query: { span, are_test_teams: areTests } } }));
  }
  return look(api.GET("/api/teams/{team_id}/overview", { params: { path: { team_id: team }, query: { span } } }));
}

function Tiles({ overview: { total } }: { overview: Overview }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
      <Tile metric="requests" value={count(total.requests)} />
      <Tile metric="errors" value={share(total.errors, total.requests)} beside={`${count(total.errors)} failed`} />
      <Tile
        metric="p95"
        value={duration(total.p95_ms)}
        beside={`p50 ${duration(total.p50_ms)} · p99 ${duration(total.p99_ms)}`}
      />
      <Tile metric="spend" value={rupees(total.spent_micro_inr)} beside={`for ${count(total.tokens)} tokens`} />
      <Tile
        metric="cacheHits"
        value={share(total.cache_hits, total.requests)}
        beside={`${count(total.cache_hits)} answers`}
      />
      <Tile
        metric="fallbacks"
        value={count(total.fallbacks)}
        beside={`${share(total.fallbacks, total.requests)} of all requests`}
      />
    </div>
  );
}

function Charts({ overview }: { overview: Overview }) {
  const { points } = overview;
  const times = nameSteps(overview);
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Requests">
        <TimeChart
          title="Requests"
          kind="columns"
          unit="count"
          times={times}
          series={[{ name: "requests", color: "chart", values: points.map((point) => point.requests) }]}
        />
      </Card>
      <Card title="Failed requests">
        <TimeChart
          title="Failed requests"
          kind="columns"
          unit="count"
          times={times}
          series={[{ name: "failed", color: "chart-bad", values: points.map((point) => point.errors) }]}
        />
      </Card>
      <Card title="Delay">
        <TimeChart
          title="Delay"
          kind="lines"
          unit="duration"
          times={times}
          series={[
            { name: "p50", color: "chart-low", values: points.map((point) => point.p50_ms) },
            { name: "p95", color: "chart-middle", values: points.map((point) => point.p95_ms) },
            { name: "p99", color: "chart-high", values: points.map((point) => point.p99_ms) },
          ]}
        />
      </Card>
      <Card title="Spend">
        <TimeChart
          title="Spend"
          kind="columns"
          unit="rupees"
          times={times}
          series={[{ name: "spent", color: "chart", values: points.map((point) => point.spent_micro_inr) }]}
        />
      </Card>
    </div>
  );
}
