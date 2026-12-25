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
import type { ModelKind } from "@/words/providers";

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
    look(api.GET("/api/teams/{team_id}/models", path)).then(namesOfMine),
    look(api.GET("/api/teams/{team_id}/routes", path)).then(namesOfMine),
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

/** What this person may use for a chat. Everything else would be refused. */
function namesOfMine(all: { name: string; is_mine: boolean; kind: ModelKind }[]): string[] {
  return all.filter((one) => one.is_mine && one.kind === "chat").map((one) => one.name);
}
