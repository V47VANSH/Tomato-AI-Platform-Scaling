import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { CustomModels } from "@/app/teams/[team]/models/custom-models";
import { Models } from "@/app/teams/[team]/models/models";
import { Providers } from "@/app/teams/[team]/models/providers";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Models" };

export default async function ModelsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const [{ team, permissions }, platform, models] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/models", { params: { path: { team_id: id } } })),
  ]);
  const seesPlatform = team.is_platform && platform.has("platform.settings.read");
  const providers = seesPlatform ? await look(api.GET("/api/platform/providers")) : [];
  const mayManage = platform.has("platform.providers.manage");
  const mayPrice = platform.has("platform.prices.manage");
  return (
    <>
      <PageHead
        title="Models"
        about="Every request goes through the gateway to one of these. It counts tokens and rupees, and asks another model if one fails."
      />
      <Models team={id} models={models} mayAsk={new Rights(permissions).has("development_keys.create")} />
      {seesPlatform && (
        <>
          <CustomModels
            team={id}
            providers={providers.filter((provider) => provider.is_custom)}
            mayPrepare={platform.has("platform.models.prepare")}
            mayManage={mayManage}
            mayPrice={mayPrice}
          />
          <Providers
            providers={providers.filter((provider) => !provider.is_custom)}
            mayManage={mayManage}
            mayPrice={mayPrice}
          />
        </>
      )}
    </>
  );
}
