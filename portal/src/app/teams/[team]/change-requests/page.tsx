import type { Metadata } from "next";
import Link from "next/link";

import { Request } from "@/app/teams/[team]/change-requests/request";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, readPlatformRights } from "@/control-plane/frame";
import type { ChangeRequest } from "@/control-plane/schema";

export const metadata: Metadata = { title: "Change requests" };

export default async function ChangeRequestsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const [{ team }, me, platform] = await Promise.all([readFrame(id), readMe(), readPlatformRights()]);
  const isForAll = team.is_platform && platform.has("platform.settings.read");
  const requests = await readRequests(id, isForAll);
  const waiting = requests.filter((one) => one.status === "waiting");
  const decided = requests.filter((one) => one.status !== "waiting");
  const list = (some: ChangeRequest[]) => (
    <ul className="divide-line divide-y">
      {some.map((one) => (
        <Request key={one.id} request={one} me={me.id} rights={platform} withTeam={isForAll} />
      ))}
    </ul>
  );
  return (
    <>
      <PageHead
        title="Change requests"
        about="What nobody may do alone: one person asks, and somebody else of the Platform team decides."
      />
      <Card title="Waiting" isFlush>
        {waiting.length > 0 ? (
          list(waiting)
        ) : (
          <NothingHere title="Nothing waits">
            A bigger cap is asked for under{" "}
            <Link href={`/teams/${id}/budgets`} prefetch={false} className="text-ink underline underline-offset-4">
              Budgets and limits
            </Link>
            {isForAll && ", and a custom model for all teams under Models"}.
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
