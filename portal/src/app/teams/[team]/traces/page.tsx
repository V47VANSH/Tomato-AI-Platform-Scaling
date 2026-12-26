import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Filters } from "@/app/teams/[team]/traces/filters";
import { Lines } from "@/app/teams/[team]/traces/lines";
import { buttonLook } from "@/components/button";
import { Card } from "@/components/card";
import { Choices } from "@/components/choices";
import { DownloadLink } from "@/components/download-link";
import { NoRight } from "@/components/no-right";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { TracePage } from "@/control-plane/schema";
import { oneOf, readText, type Search, withSearch } from "@/words/address";

export const metadata: Metadata = { title: "Request traces" };

const SPANS = [
  { span: "hour", name: "1 hour" },
  { span: "day", name: "24 hours" },
  { span: "week", name: "7 days" },
  { span: "month", name: "30 days" },
] as const;

export default async function TracesPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const [{ team: id }, search] = [await params, await searchParams];
  const [{ team, permissions }, platform] = await Promise.all([readFrame(id), readPlatformRights()]);
  const isForAll = team.is_platform && platform.has("platform.usage.read");
  if (!isForAll && !new Rights(permissions).has("usage.read") && !platform.has("platform.usage.read")) {
    return <NoRight needed="See usage, cost and traces" />;
  }

  const areTests = isForAll && search.tests === "1";
  const { lines, next } = await readLines(id, search, isForAll, areTests);
  const link = (changes: Record<string, string | undefined>) =>
    withSearch(`/teams/${id}/traces`, search, { older_time: undefined, older_id: undefined, ...changes });
  const span = oneOf(search.span, ["day", "hour", "week", "month"]);
  const isLater = !!search.older_time;
  return (
    <>
      <PageHead
        title="Request traces"
        about="Every request, with what happened to it. Kept for 90 days, and the text of its messages for 7."
        actions={
          <>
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
              options={SPANS.map((one) => ({
                name: one.name,
                href: link({ span: one.span }),
                isChosen: one.span === span,
              }))}
            />
            {!isForAll && <DownloadLink href={withSearch(`/teams/${id}/downloads/requests`, search, {})} />}
          </>
        }
      />
      <Filters team={id} search={search} />
      <Card isFlush>
        {lines.length === 0 ? (
          <NothingHere title="No request fits">Choose a longer time, or fewer filters.</NothingHere>
        ) : (
          <Lines lines={lines} withTeam={isForAll} />
        )}
      </Card>
      {(next || isLater) && (
        <nav aria-label="More requests" className="flex justify-between gap-2">
          {isLater ? (
            <Link className={buttonLook("plain")} href={link({})} prefetch={false}>
              Back to the newest
            </Link>
          ) : (
            <span />
          )}
          {next && (
            <Link
              className={buttonLook("plain")}
              href={link({ older_time: next.started_at, older_id: next.request_id })}
              prefetch={false}
            >
              Older requests
            </Link>
          )}
        </nav>
      )}
    </>
  );
}

const ONLY = ["", "errors", "refused", "fallbacks", "cache_hits"] as const;

async function readLines(team: string, search: Search, isForAll: boolean, areTests: boolean): Promise<TracePage> {
  const slower = Number(readText(search.slower_than_ms));
  const query = {
    span: oneOf(search.span, ["day", "hour", "week", "month"]),
    only: oneOf(search.only, ONLY) || undefined,
    model: readText(search.model),
    route: readText(search.route),
    application: readText(search.application),
    conversation: readText(search.conversation),
    slower_than_ms: Number.isInteger(slower) && slower > 0 ? slower : undefined,
    older_time: readText(search.older_time),
    older_id: readText(search.older_id),
  };
  const api = await controlPlane();
  if (isForAll) {
    return look(api.GET("/api/platform/requests", { params: { query: { ...query, are_test_teams: areTests } } }));
  }
  return look(api.GET("/api/teams/{team_id}/requests", { params: { path: { team_id: team }, query } }));
}
