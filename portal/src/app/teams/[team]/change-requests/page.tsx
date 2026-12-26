import type { Metadata } from "next";
import Link from "next/link";

import { Request } from "@/app/teams/[team]/change-requests/request";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, readPlatformRights, Rights } from "@/control-plane/frame";
import type { ChangeRequest } from "@/control-plane/schema";

export const metadata: Metadata = { title: "Change requests" };

export default async function ChangeRequestsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const [{ team, permissions }, me, platform] = await Promise.all([readFrame(id), readMe(), readPlatformRights()]);
  const isForAll = team.is_platform && platform.has("platform.settings.read");
  const requests = await readRequests(id, isForAll);
  const waiting = requests.filter((one) => one.status === "waiting");
  const decided = requests.filter((one) => one.status !== "waiting");
  const rights = new Rights(permissions);
  const mayGive = rights.has("access.manage") ? "everything" : await readWhatIManage(id, waiting);
  const mayDecide = ({ proposal, decided_in_team_id }: ChangeRequest) => {
    if (proposal.kind === "budget_cap") return platform.has("platform.budget_caps.approve");
    if (proposal.kind === "endpoint") return platform.has("platform.endpoints.approve");
    if (proposal.kind === "tool") return platform.has("platform.tools.approve");
    if (proposal.kind === "release") return decided_in_team_id === id && rights.has("releases.approve");
    return decided_in_team_id === id && (mayGive === "everything" || mayGive.has(proposal.thing_id));
  };
  const list = (some: ChangeRequest[]) => (
    <ul className="divide-line divide-y">
      {some.map((one) => (
        <Request key={one.id} request={one} me={me.id} mayDecide={mayDecide(one)} team={id} />
      ))}
    </ul>
  );
  return (
    <>
      <PageHead
        title="Change requests"
        about="What nobody may do alone: one person asks, and somebody else decides. The Platform team decides about money, new models and new tools, whoever manages a thing about access to it, and a second person of your team about a prompt for production."
      />
      <Card title="Waiting" isFlush>
        {waiting.length > 0 ? (
          list(waiting)
        ) : (
          <NothingHere title="Nothing waits">
            Access is asked for under{" "}
            <Link href={`/teams/${id}/access`} prefetch={false} className="text-ink underline underline-offset-4">
              My access
            </Link>
            , a bigger cap under{" "}
            <Link href={`/teams/${id}/budgets`} prefetch={false} className="text-ink underline underline-offset-4">
              Budgets and rate limits
            </Link>
            {isForAll && ", a provider account under Provider accounts, and tools under Tools"}.
          </NothingHere>
        )}
      </Card>
      {decided.length > 0 && (
        <Card title="Decided" isFlush>
          {list(decided)}
        </Card>
      )}
    </>
  );
}

async function readRequests(team: string, isForAll: boolean): Promise<ChangeRequest[]> {
  const api = await controlPlane();
  if (isForAll) return look(api.GET("/api/platform/change-requests"));
  return look(api.GET("/api/teams/{team_id}/change-requests", { params: { path: { team_id: team } } }));
}

/** Somebody can manage a single thing without managing all access of the team. Asked only if it matters. */
async function readWhatIManage(team: string, waiting: ChangeRequest[]): Promise<Set<string>> {
  const isAboutAccess = waiting.some((one) => one.proposal.kind === "access" && one.decided_in_team_id === team);
  if (!isAboutAccess) return new Set();
  const api = await controlPlane();
  const things = await look(api.GET("/api/teams/{team_id}/things", { params: { path: { team_id: team } } }));
  return new Set(things.filter((thing) => thing.may_manage).map((thing) => thing.id));
}
