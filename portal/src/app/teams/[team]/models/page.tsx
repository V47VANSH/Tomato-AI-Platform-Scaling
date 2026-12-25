import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Models } from "@/app/teams/[team]/models/models";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Models" };

export default async function ModelsPage({ params }: TeamPage) {
  const { team } = await params;
  const api = await controlPlane();
  const [{ permissions }, models] = await Promise.all([
    readFrame(team),
    look(api.GET("/api/teams/{team_id}/models", { params: { path: { team_id: team } } })),
  ]);
  return (
    <>
      <PageHead
        title="Models"
        about="Every request goes through the gateway to one of these. It counts tokens and rupees, and asks another model if one fails."
      />
      <Models team={team} models={models} mayAsk={new Rights(permissions).has("development_keys.create")} />
    </>
  );
}
