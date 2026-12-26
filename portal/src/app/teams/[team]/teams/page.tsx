import type { Metadata } from "next";
import { notFound } from "next/navigation";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Teams } from "@/app/teams/[team]/teams/teams";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Teams and budget caps" };

export default async function TeamsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const [{ team }, rights] = await Promise.all([readFrame(id), readPlatformRights()]);
  if (!team.is_platform || !rights.has("platform.settings.read")) notFound();
  const api = await controlPlane();
  const [teams, accounts] = await Promise.all([
    look(api.GET("/api/platform/teams")),
    look(api.GET("/api/platform/accounts")),
  ]);
  return (
    <>
      <PageHead
        title="Teams and budget caps"
        about="Every team has its own people, keys, budget and access, and sees nothing of the others."
      />
      <Teams teams={teams} people={accounts.filter((one) => !one.is_disabled)} rights={rights} />
    </>
  );
}
