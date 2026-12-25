import { randomUUID } from "node:crypto";

import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Playground } from "@/app/teams/[team]/playground/playground";
import { NoRight } from "@/components/no-right";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import { settings } from "@/settings";
import { oneOf, type Search } from "@/words/address";

export const metadata: Metadata = { title: "Playground" };

export default async function PlaygroundPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const { team: id } = await params;
  const { permissions } = await readFrame(id);
  if (!new Rights(permissions).has("development_keys.create")) {
    return <NoRight needed="Make a personal key for development, and use the playground" />;
  }
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [models, routes] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/models", path)).then((all) => all.map(({ name }) => name)),
    look(api.GET("/api/teams/{team_id}/routes", path)).then((all) => all.map(({ name }) => name)),
  ]);
  return (
    <>
      <PageHead
        title="Playground"
        about="Ask a model before you write a program. You need no key, and this team pays for it."
      />
      <Playground
        team={id}
        conversation={randomUUID()}
        routes={routes}
        models={models}
        first={oneOf((await searchParams).model, ["auto", ...routes, ...models])}
        gateway={settings.publicGateway}
      />
    </>
  );
}
