import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Models } from "@/app/teams/[team]/models/models";
import { WebServices } from "@/app/teams/[team]/models/web-services";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import { settings } from "@/settings";

export const metadata: Metadata = { title: "Models" };

export default async function ModelsPage({ params }: TeamPage) {
  const { team } = await params;
  const api = await controlPlane();
  const [{ permissions }, models] = await Promise.all([
    readFrame(team),
    look(api.GET("/api/teams/{team_id}/models", { params: { path: { team_id: team } } })),
  ]);
  const mayAsk = new Rights(permissions).has("development_keys.create");
  const services = models.filter((one) => one.kind === "service");
  return (
    <>
      <PageHead
        title="Models"
        about="Every request goes through the gateway to one of these. It counts tokens and rupees, and asks another model if one fails."
      />
      <Models team={team} models={models.filter((one) => one.kind !== "service")} mayAsk={mayAsk} />
      {services.length > 0 && (
        <WebServices team={team} services={services} gateway={settings.publicGateway} mayAsk={mayAsk} />
      )}
    </>
  );
}
