import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import {
  chooseDefault,
  removeRoute,
  removeSharedRoute,
  saveRoute,
  saveSharedRoute,
} from "@/app/teams/[team]/routes/actions";
import { Routes } from "@/app/teams/[team]/routes/routes";
import { WhoAnswers } from "@/app/teams/[team]/routes/who-answers";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { Model } from "@/control-plane/schema";
import type { ModelKind } from "@/words/providers";

export const metadata: Metadata = { title: "Virtual models" };

export default async function RoutesPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ team, permissions }, platform, routes, models] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/routes", path)),
    look(api.GET("/api/teams/{team_id}/models", path)).then(withoutServices),
  ]);
  const seesPlatform = team.is_platform && platform.has("platform.settings.read");
  const rights = new Rights(permissions);
  const mine = (all: { name: string; is_mine: boolean; kind: ModelKind }[]) =>
    all.filter((one) => one.is_mine && one.kind === "chat").map((one) => one.name);
  const shared = seesPlatform ? await look(api.GET("/api/platform/routes")) : [];
  return (
    <>
      <PageHead
        title="Virtual models"
        about="One name with several models behind it. A model can fail, or be replaced, and no program has to change."
      />
      <Routes
        team={id}
        title="Virtual models"
        about="A program that names none of them writes “auto”."
        routes={routes}
        models={models.filter((model) => model.has_team)}
        mayEdit={rights.has("routes.edit")}
        save={saveRoute.bind(null, id)}
        remove={removeRoute.bind(null, id)}
        choose={chooseDefault.bind(null, id)}
        hasReports={rights.has("usage.read") || platform.has("platform.usage.read")}
      />
      {seesPlatform && (
        <Routes
          team={id}
          title="Virtual models for all teams"
          about="Every team can use them. “default” serves every team that has chosen no other."
          routes={shared}
          models={models.filter((model) => model.is_approved)}
          mayEdit={platform.has("platform.routes.prepare")}
          save={saveSharedRoute}
          remove={removeSharedRoute}
          isOfThePlatform
        />
      )}
      {rights.has("development_keys.create") && <WhoAnswers team={id} routes={mine(routes)} models={mine(models)} />}
    </>
  );
}

/** A call of a web service can have an effect, so no route may send it to a second one. */
function withoutServices(models: Model[]): Model[] {
  return models.filter((one) => one.kind !== "service");
}
