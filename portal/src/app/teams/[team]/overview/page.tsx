import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { PageHead } from "@/components/page-head";
import { readFrame } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Overview" };

export default async function OverviewPage({ params }: TeamPage) {
  const { team } = await readFrame((await params).team);
  return <PageHead title="Overview" about={team.name} />;
}
