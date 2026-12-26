import type { Metadata } from "next";
import Link from "next/link";

import { Call } from "@/app/teams/[team]/approvals/call";
import { Refunds } from "@/app/teams/[team]/approvals/refunds";
import { CompanyRules, Rules } from "@/app/teams/[team]/approvals/rules";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { WaitingCall } from "@/control-plane/schema";

export const metadata: Metadata = { title: "Tool approvals" };

export default async function ApprovalsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const api = await controlPlane();
  const [{ team, role, permissions }, platform, rules, members] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/tool-rules", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
  ]);
  const rights = new Rights(permissions);
  const mayDecide = rights.has("tool_calls.approve");
  const calls = role ? await look(api.GET("/api/teams/{team_id}/tool-calls", path)) : null; // only for members
  const mayRefund = rights.has("refunds.approve");
  const refunds = mayRefund ? await look(api.GET("/api/teams/{team_id}/refunds", path)) : null;
  const mayCoverOthers = team.is_platform && platform.has("platform.guardrails.manage");
  const allTeams = mayCoverOthers ? await look(api.GET("/api/platform/teams")) : undefined;
  return (
    <>
      <PageHead title="Tool approvals" about="What agents and programs may do only after a person has looked at it." />
      {refunds && (refunds.rules || refunds.refunds.length > 0) && <Refunds team={id} {...refunds} />}
      {calls && <Calls team={id} calls={calls} mayDecide={mayDecide} />}
      {rules.companys.length > 0 && <CompanyRules rules={rules.companys} />}
      <Rules
        team={id}
        rules={rules.own}
        people={Object.fromEntries(members.map((member) => [member.id, member.email ?? member.name]))}
        allTeams={allTeams?.map((one) => ({ id: one.id, name: one.name }))}
        mayEdit={rights.has("guardrails.edit")}
      />
      <p className="text-muted max-w-2xl">
        A single tool can also be marked so that each call of it waits. That is set{" "}
        <Link href={`/teams/${id}/tools`} prefetch={false} className="text-ink underline underline-offset-4">
          at its server
        </Link>
        .
      </p>
    </>
  );
}

function Calls({ team, calls, mayDecide }: { team: string; calls: WaitingCall[]; mayDecide: boolean }) {
  const waiting = calls.filter((call) => call.status === "waiting");
  const decided = calls.filter((call) => call.status !== "waiting");
  const list = (some: WaitingCall[]) => (
    <ul className="divide-line divide-y">
      {some.map((call) => (
        <Call key={call.id} team={team} call={call} mayDecide={mayDecide} />
      ))}
    </ul>
  );
  return (
    <>
      <Card
        title="Calls of tools that wait"
        about={
          mayDecide
            ? "An approval counts once, for exactly these values, within a day."
            : "What you have asked for yourself."
        }
        isFlush
      >
        {waiting.length > 0 ? (
          list(waiting)
        ) : (
          <NothingHere title="No call waits">
            Whoever wanted one is told to send it again after the approval.
          </NothingHere>
        )}
      </Card>
      {decided.length > 0 && (
        <Card title="Decided calls" isFlush>
          {list(decided)}
        </Card>
      )}
    </>
  );
}
