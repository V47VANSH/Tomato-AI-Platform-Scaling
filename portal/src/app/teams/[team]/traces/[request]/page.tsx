import type { Metadata } from "next";
import Link from "next/link";

import { Attempts } from "@/app/teams/[team]/traces/[request]/attempts";
import { Conversation } from "@/app/teams/[team]/traces/[request]/conversation";
import { Opinions } from "@/app/teams/[team]/traces/[request]/opinions";
import { PolicyFindings } from "@/app/teams/[team]/traces/[request]/policy-findings";
import { Result } from "@/app/teams/[team]/traces/lines";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CopyButton } from "@/components/copy-button";
import { Facts } from "@/components/facts";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Search } from "@/words/address";
import { count, duration, exactRupees } from "@/words/numbers";
import { DATA_LEVELS } from "@/words/providers";
import { moment } from "@/words/times";
import { CACHE, describeGuards } from "@/words/traces";

export const metadata: Metadata = { title: "One request" };

type Parts = { params: Promise<{ team: string; request: string }>; searchParams: Promise<Search> };

export default async function TracePage({ params, searchParams }: Parts) {
  const { team, request } = await params;
  const path = { team_id: team, request_id: request };
  const trace = await look(
    (await controlPlane()).GET("/api/teams/{team_id}/requests/{request_id}", { params: { path } }),
  );
  const rights = new Rights((await readFrame(team)).permissions);
  const mayRead = rights.has("messages.read");
  const wantsText = (await searchParams).text === "1";
  return (
    <>
      <PageHead
        title="One request"
        about={
          <span className="flex flex-wrap items-center gap-2">
            <code className="font-mono text-xs">{trace.request_id}</code>
            <CopyButton text={trace.request_id} label="Copy the id" />
          </span>
        }
        actions={<ButtonLink href={`/teams/${team}/traces`}>All requests</ButtonLink>}
      />
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="What happened">
          <Facts
            facts={[
              ["When", moment(trace.started_at)],
              ["Result", <Result key="result" line={trace} />],
              ["Status", trace.error_code ? `${trace.status_code}, ${trace.error_code}` : trace.status_code],
              [
                "Asked for",
                `${trace.requested_model} (virtual model ${trace.route}, ${trace.strategy.replaceAll("_", " ")})`,
              ],
              ["Answered by", trace.served_model ? `${trace.served_model} of ${trace.served_provider}` : "nobody"],
              ["Cache", CACHE[trace.cache_result] ?? trace.cache_result],
              ["Guardrails", describeGuards(trace)],
            ]}
          />
        </Card>
        <Card title="Time and cost">
          <Facts
            facts={[
              ["Total time", duration(trace.total_ms)],
              ["Until the first word", duration(trace.first_token_ms)],
              ["Added by the gateway", duration(trace.overhead_ms)],
              ["Sent as a stream", trace.is_stream ? "yes" : "no"],
              ["Tokens read", count(trace.input_tokens)],
              ["Tokens written", count(trace.output_tokens)],
              ["Cost", exactRupees(trace.cost_micro_inr)],
            ]}
          />
        </Card>
      </div>
      <PolicyFindings path={path} trace={trace} mayJudge={mayRead} />
      {trace.kind !== "tool" && trace.served_model && <Opinions path={path} mayJudge={rights.has("usage.read")} />}
      <Attempts attempts={trace.attempts} />
      <Card title="Who asked">
        <Facts
          facts={[
            ["Name", trace.caller ?? "not known any more"],
            ["With", trace.api_key_id ? "an API key" : "a pass of the console"],
            ["Application", `${trace.application}, ${trace.environment}`],
            ["Kind of caller", trace.actor_kind],
            ["For whom", trace.on_behalf_of ?? "for themselves"],
            [
              "Conversation",
              trace.session_id ? (
                <Link
                  key="conversation"
                  className="underline"
                  href={`/teams/${team}/traces?span=month&conversation=${encodeURIComponent(trace.session_id)}`}
                  prefetch={false}
                >
                  all its requests
                </Link>
              ) : (
                "none"
              ),
            ],
            ["How sensitive", trace.data_level ? DATA_LEVELS[trace.data_level].about : "not known"],
            [
              "Labels",
              Object.entries(trace.labels ?? {})
                .map(([name, value]) => `${name} = ${value}`)
                .join(", ") || "none",
            ],
            [
              "Part of",
              trace.parent_request_id ? (
                <Link
                  key="parent"
                  className="underline"
                  href={`/teams/${team}/traces/${trace.parent_request_id}`}
                  prefetch={false}
                >
                  another request
                </Link>
              ) : (
                "nothing larger"
              ),
            ],
          ]}
        />
      </Card>
      <Conversation path={path} mayRead={mayRead} wantsText={wantsText} />
    </>
  );
}
