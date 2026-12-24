import { redirect } from "next/navigation";

import type { TeamPage } from "@/app/teams/[team]/layout";

export default async function Team({ params }: TeamPage) {
  redirect(`/teams/${(await params).team}/overview`);
}
